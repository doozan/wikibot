#!/usr/bin/python3

import csv
import sys
import urllib.parse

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


def has_real_entry(wordlist, title):
    for word in wordlist.get_words(title):
        for sense in word.senses:
            if not sense.gloss.startswith("used in"):
                return True
    return False

def get_preferred_case(filename):
    preferred_case = {}
    seen = set()
    with open(filename) as infile:
        for line in infile:
            word, count = line.strip().split('\t')
            word_lc = word.lower()
            if word_lc in seen:
                continue
            seen.add(word_lc)
            if word_lc not in preferred_case:
                preferred_case[word_lc] = word

    return preferred_case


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

#        if lemma != "palabras":
#            continue

 #       print(lemma,pos)

        words = get_entries(wordlist, lemma, pos)
        for word in words:
            genders = parse_genders(getattr(word, "genders", ""))
  #          print(genders)

            if "m-p" in genders or "f-p" in genders:
                for singular in get_singular_forms(wordlist, lemma, word):
                    key = (singular, pos)
#                    print(key)
                    if key in counts:
#                        print("old", counts[(lemma, pos)])
                        counts[(lemma, pos)] = max(0, counts[(lemma, pos)] - counts[key])
#                        print("new", counts[(lemma, pos)])

            if "f" in genders:
                for masculine in get_masculine_forms(wordlist, lemma, word):
                    key = (masculine, pos)
#                    print(key)
                    if key in counts:
#                        print("old", counts[(lemma, pos)])
                        counts[(lemma, pos)] = max(0, counts[(lemma, pos)] - counts[key])
#                        print("new", counts[(lemma, pos)])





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




def main():

    import argparse

    parser = argparse.ArgumentParser(description="Generate list of missing forms")
    parser.add_argument("--wiki-forms", help="wiktionary allforms list", required=True)
    parser.add_argument("--wiki-data", help="wiktionary data file", required=True)
    parser.add_argument("--drae-links", help="drae links database", required=True)
    parser.add_argument("--freq", help="drae frequency list", required=True)
    parser.add_argument("--counts", help="word count data file", required=True)
    parser.add_argument("--drae-data", help="drae.data file", required=True)
    parser.add_argument("--ignore", help="lines to ignore")
    parser.add_argument("--min-len", type=int, default=0)
    parser.add_argument("--min-use", type=int, default=0)
    args = parser.parse_args()

    wiki_forms = AllForms.from_file(args.wiki_forms)

    wiki_words = Wordlist.from_file(args.wiki_data)
    drae_words = Wordlist.from_file(args.drae_data)

    preferred_case = get_preferred_case(args.counts)

    drae_links, must_link_by_id = DraeFixer.load_links(args.drae_links)

    counts = get_counts(args.freq)

    adjust_counts(counts, wiki_words)


    res = []
    res.append("<!--IGNORE (any items inside this comment block will be excluded from the report when this page is refreshed)")
    ignore_lines = set()
    if args.ignore:
        with open(args.ignore) as infile:
            for line in infile:
                line = line.rstrip()
                res.append(line)
                if line.startswith(":"):
                    ignore_lines.add(line)
    res.append("-->\n")

    results = []
    prev = None
    for word in drae_words.iter_all_words():
        if (word.word, word.pos) == prev:
            continue
        prev = (word.word, word.pos)
        count_lemma = word.word.replace("[", "").replace("]", "")
        count = int(counts.get((count_lemma, word.pos), 0))

        for lemma in get_forms(word.word):
            #print((word.word, word.pos), count, get_forms(word.word),  file=sys.stderr)
    #        print(word.word, count)
    #        exit()
            if args.min_use and count < args.min_use:
                continue

            if wiki_forms.has_lemma(lemma):
                continue

            if lemma.endswith("r") and wiki_forms.has_form(lemma, "v") and wiki_forms.has_lemma(lemma + "se", "v"):
                continue

            if lemma.endswith("rse") and wiki_forms.has_form(lemma, "v") and wiki_forms.has_lemma(lemma[:-2], "v"):
                continue

            if args.min_len and all(len(f.split()) < args.min_len for f in forms):
                continue

            if not has_real_entry(drae_words, lemma):
                print("Skipping placeholder", lemma, file=sys.stderr)
                continue

            clean_lemma = lemma.replace("[", "").replace("]", "")
            targets = drae_links.get(clean_lemma)

            if "hijo de Dios" in clean_lemma:
                print("XXXXX", (count,lemma,targets, word.word, get_forms(word.word)), file=sys.stderr)

            if not targets:
                print("No link", lemma, file=sys.stderr)
            else:
                results.append((count, lemma, targets))

    results.sort(key=lambda x: (x[0]*-1, x[1]))

    total = 0
    for count, lemma, targets in results:

        if " " not in lemma:
            alt_case = preferred_case.get(lemma, lemma)
            if alt_case != lemma:
                #print("Skipping alt-case", lemma, alt_case, file=sys.stderr)
                continue

        links = []
        for target in sorted(set(targets)):

            link_id = must_link_by_id.get(target)
            if link_id:
                url_target = f"https://dle.rae.es/{link_id}"
                links.append(f"[{url_target} {target}]")
            else:
                url_target = "https://dle.rae.es/" + urllib.parse.quote(target)
                links.append(f"[{url_target} {target}]")

        wiki_links = []
        if lemma.startswith("¿") and lemma.endswith("?"):
            wiki_links.append("¿[[" + lemma[1:-1] + "]]?")
        else:
            wiki_links.append(f"[[{lemma}]]")

        drae = ', '.join(links)
        wiki = ', '.join(wiki_links)

        line = f": {wiki}: {drae}"
        if line not in ignore_lines:
            res.append(line)
            total += 1
        else:
            print("dup", line, (count, lemma, targets), file=sys.stderr)

    res.insert(0,f"({total} entries); used at least {args.min_use} times in Google Ngram corpus 2010-2019, sorted by frequency of use")
    for line in res:
        print(line)

if __name__ == "__main__":
    main()
