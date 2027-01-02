#!/usr/bin/python3

import csv
import re
import sys
import urllib.parse
from pathlib import Path


from autodooz.fix_es_drae import DraeFixer
from collections import defaultdict
from enwiktionary_wordlist.all_forms import AllForms
from enwiktionary_wordlist.wordlist import Wordlist
from spanish_tools.freq import NgramPosProbability


from drae.drae_utils import get_forms

from enwiktionary_templates.module.es_headword import do_noun, do_adjective

def make_noun_forms(lemma):
    data = {}
    do_noun(lemma, {'f': "+"}, data)
    return make_forms(data)

def make_adj_forms(lemma):
    data = {}
    do_adjective(lemma, {'f': "+"}, data)
    return make_forms(data)

def make_forms(data):

    results = defaultdict(list)

    for item in data.get("inflections",[]):
        for form in item.get('',[]):
            formtype = noun_form_types.get(item["label"])
            if not formtype:
                continue

            # items can be a list of strings
            if hasattr(form, 'casefold'):
                results[formtype].append(form)

            # or a list of dicts with accelerators
            else:
                results[formtype].append(form["term"])

    return results

noun_form_types = {
    "masculine": "m",
    "feminine": "f",
    "plural": "pl",
    "masculine plural": "pl",
    "feminine plural": "fpl",
}


def is_only_placeholder(wordlist, title):
    return all(
        sense.gloss.startswith("used in")
        for word in wordlist.get_words(title)
        for sense in word.senses
    )

def is_obsolete(wordlist, title):
    return all(
        (sense.qualifier and ("desusado" in sense.qualifier or "obsol" in sense.qualifier))
        for word in wordlist.get_words(title)
        for sense in word.senses
    )

def get_counts(filename):
    counts = {}

    with open(filename, "r", encoding="utf-8", newline="") as infile:
        reader = csv.DictReader(infile, delimiter="\t")
        if not reader.fieldnames:
            raise ValueError("frequency CSV has no header")

        lemma_field = "lemma" if "lemma" in reader.fieldnames else "spanish"
        for row in reader:
            if not {"count", lemma_field, "pos"} <= set(row):
                raise ValueError("frequency CSV must contain count, lemma/spanish, and pos columns")

            lemma = (row[lemma_field] or "").strip()
            pos = (row["pos"] or "").strip()
            if not lemma or not pos:
                continue

            count = int(row["count"])
            key = (lemma, pos)
            counts[key] = counts.get(key, 0) + count

    return counts




def adjust_counts(counts, wordlist):
    for (lemma, pos), count in list(counts.items()):
        if pos != "n":
            continue

        words = get_entries(wordlist, lemma, pos)
        for word in words:
            genders = parse_genders(getattr(word, "genders", ""))

            if "m-p" in genders or "f-p" in genders:
                for singular in get_singular_forms(wordlist, lemma, word):
                    key = (singular, pos)
                    if key in counts:
                        counts[(lemma, pos)] = max(0, counts[(lemma, pos)] - counts[key])

            if "f" in genders:
                for masculine in get_masculine_forms(wordlist, lemma, word):
                    key = (masculine, pos)
                    if key in counts:
                        counts[(lemma, pos)] = max(0, counts[(lemma, pos)] - counts[key])





def get_entries(wordlist, lemma, pos):
    return wordlist.get_words(lemma, pos)


def parse_genders(genders):
    if not genders:
        return set()

    if isinstance(genders, (list, tuple, set)):
        return {str(gender).strip() for gender in genders if str(gender).strip()}

    separators = str(genders).replace("/", " ").replace(";", " ").replace(",", " ").replace("|", " ")
    return {gender.strip() for gender in separators.split() if gender.strip()}


def matches_plural_form(word, lemma):
    forms = getattr(word, "forms", {})
    return lemma in set(
        form
        for formtype in ("pl", "fpl")
        for form in forms.get(formtype, [])
    )


def get_singular_forms(wordlist, lemma, word):
    candidates = []

    forms = getattr(word, "forms", {})
    for formtype in ("m", "f", "mf"):
        candidates.extend(forms.get(formtype, []))

    if lemma.endswith("es"):
        candidates.append(lemma[:-2])
    elif lemma.endswith("s") and len(lemma) > 1:
        candidates.append(lemma[:-1])

    singulars = []
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate or candidate == lemma:
            continue
        noun_forms = make_noun_forms(candidate)
        if lemma in noun_forms.get("pl", []) or lemma in noun_forms.get("fpl", []):
            candidate_entries = get_entries(wordlist, candidate, "n")
            if any(
                parse_genders(entry.genders) & {"m", "f", "mf"}
                and matches_plural_form(entry, lemma)
                for entry in candidate_entries
            ):
                singulars.append(candidate)

    return dict.fromkeys(singulars)


def get_masculine_forms(wordlist, lemma, word):
    candidates = list(getattr(word, "forms", {}).get("m", []))

    if lemma.endswith("esa"):
        candidates.append(lemma[:-3] + "és")
    elif lemma.endswith("isa"):
        candidates.append(lemma[:-3] + "o")
    elif lemma.endswith("ina"):
        candidates.append(lemma[:-3] + "ino")
    elif lemma.endswith("ora"):
        candidates.append(lemma[:-3] + "or")
    elif lemma.endswith("triz"):
        candidates.append(lemma[:-3] + "tor")
    elif lemma.endswith("a"):
        candidates.append(lemma[:-1] + "o")

    masculines = []
    for candidate in candidates:
        candidate = candidate.strip()
        if not candidate:
            continue
        if (
            lemma in make_noun_forms(candidate).get("f", [])
        ):
            candidate_entries = get_entries(wordlist, candidate, "n")
            if any(
                lemma in getattr(entry, "forms", {}).get("f", [])
                for entry in candidate_entries
            ):
                masculines.append(candidate)

    return dict.fromkeys(masculines)


def has_lemma(wiki_forms, lemma):

    if wiki_forms.has_lemma(lemma):
        return True

    if lemma.endswith("r") and wiki_forms.has_form(lemma, "v") and wiki_forms.has_lemma(lemma + "se", "v"):
        return True

    if lemma.endswith("rse") and wiki_forms.has_form(lemma, "v") and wiki_forms.has_lemma(lemma[:-2], "v"):
        return True


def main():

    import argparse

    parser = argparse.ArgumentParser(description="Generate list of missing forms")
    parser.add_argument("--wiki-forms", help="wiktionary allforms list", required=True)
    parser.add_argument("--wiki-data", help="wiktionary data file", required=True)
    parser.add_argument("--data", help="common.data file", required=True)
    parser.add_argument("--freq", help="drae frequency list", required=True)
    parser.add_argument("--ignore", help="lines to ignore")
    parser.add_argument("--min-len", type=int, default=0)
    parser.add_argument("--limit", help="limit to first N lemmas", type=int, default=0)
    args = parser.parse_args()

    wiki_forms = AllForms.from_file(args.wiki_forms)

    wiki_words = Wordlist.from_file(args.wiki_data)
    combined_words = Wordlist.from_file(args.data)
    counts = get_counts(args.freq)

    adjust_counts(counts, wiki_words)
    sorted_lemmas = [lemma for (lemma,pos),_ in sorted(counts.items(), key=lambda x: x[1], reverse=True)]

    res = []
    res.append("<!--IGNORE-->")
    ignore_lemmas = set()
    if args.ignore:
        with open(args.ignore) as infile:
            for line in infile:
                line = line.rstrip()
                res.append(line)
                if line.startswith("; [["):
                    m = re.match(r"; \[\[(.*?)\]\]:", line)
                    if m:
                        ignore_lemmas.add(m.group(1))
    res.append("<!--/IGNORE-->\n")

    res.append("""\
==Missing lemmas==\
""")

    count = 0
    results = []
    prev = None
    for lemma in sorted_lemmas:

        # drae lemma may be in the form "dar (la) pelota [a alguien]" which would expand to two
        # wiki lemmas: ["dar la pelota", "dar pelota"]
        full_lemmas = get_forms(lemma) if ("(" in lemma or "[" in lemma)  else [lemma]

        wiki_lemmas = [] # target, display text
        for l in full_lemmas:
            if args.min_len and len(l) < args.min_len:
                continue
            if l in ignore_lemmas:
                print("IGNORE", l, file=sys.stderr)
                continue

            target = l[1:-1] if l.startswith("¿") and l.endswith("?") else l
            wiki_lemmas.append((target, l))

        if not wiki_lemmas:
            continue

        # pass if we have coverage for at least one form
        if any(has_lemma(wiki_forms, l) for l,_ in wiki_lemmas):
            continue

        if is_only_placeholder(combined_words, lemma):
            print("Skipping placeholder", lemma, file=sys.stderr)
            continue

        if is_obsolete(combined_words, lemma):
            print("Skipping obsolete", lemma, file=sys.stderr)
            continue

        links = []
        for word in combined_words.get_words(lemma):
            if word._src not in links:
                links.append(word._src)
        dict_links = ', '.join(links)

        links = []
        for target, text in wiki_lemmas:
            wiki_link = f"[[{target}|{text}]]" if target != text else f"[[{target}]]"
            links.append(wiki_link)
        wiki_links = ', '.join(links)

        line = f"; {wiki_links}: {dict_links}"
        res.append(line)
        #print(lemma, lemmas, drae_targets, damer_targets, file=sys.stderr)
        #print(line, file=sys.stderr)

        count += 1
        if args.limit and count >= args.limit:
            break

    res.insert(0,f"(top {count} missing lemmas); sorted by number of uses in Google Ngram corpus 1950-2019")
    for line in res:
        print(line)

if __name__ == "__main__":
    main()
