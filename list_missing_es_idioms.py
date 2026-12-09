#!/usr/bin/python3

import argparse
import ast
import re
import urllib
from pathlib import Path
import mwparserfromhell as mwparser

from enwiktionary_wordlist.all_forms import AllForms
from autodooz.fix_es_drae import DraeFixer


PREPOSITION_RE = re.compile(r"(?<!:):([^/:+<>|]+)")
NON_PREPOSITION_CODES = {"ac", "dat", "ger"}


def iter_obj_templates(wikicode):
    for template in wikicode.filter_templates(recursive=True):
        if template.name.strip().casefold() != "+obj" or not template.has(1):
            continue
        language = template.get(1).value.strip_code().strip().casefold()
        if language == "es":
            yield template


def has_reflexive_label(wikicode):
    for template in wikicode.filter_templates(recursive=True):
        if template.name.strip().casefold() != "lb" or not template.has(1):
            continue
        language = template.get(1).value.strip_code().strip().casefold()
        if language != "es":
            continue
        if any(
            not param.showkey
            and param.value.strip_code().strip().casefold() == "reflexive"
            for param in template.params[1:]
        ):
            return True
    return False


def remove_glosses(template):
    text = []
    gloss_depth = 0
    for char in template:
        if char == "<":
            gloss_depth += 1
        elif char == ">" and gloss_depth:
            gloss_depth -= 1
        elif not gloss_depth:
            text.append(char)
    return "".join(text)


def normalize_wiktionary_prep(prep):
    # Remove +obj argument labels like "(inf)" and unwrap linked preposition text.
    prep = prep.strip()
    if prep.endswith(")"):
        label_start = prep.rfind("(")
        if label_start != -1:
            prep = prep[:label_start].strip()

    wikicode = mwparser.parse(prep)
    for link in wikicode.filter_wikilinks():
        wikicode.replace(link, link.text or link.title)
    return " ".join(str(wikicode).split()).casefold()


def get_wiktionary_data(filename):
    uses = set()
    lemmas = set()
    with open(filename, encoding="utf-8") as infile:
        for line in infile:
            lemma = line.split(":", 1)[0].strip()
            wikicode = mwparser.parse(line)
            reflexive = has_reflexive_label(wikicode)
            for template in iter_obj_templates(wikicode):
                lemmas.add(lemma)
                comparison_lemma = lemma
                if reflexive and lemma.endswith(("ar", "er", "ir")):
                    comparison_lemma = lemma + "se"
                    lemmas.add(comparison_lemma)
                for param in template.params[1:]:
                    if param.showkey:
                        continue
                    for prep in PREPOSITION_RE.findall(remove_glosses(str(param.value))):
                        prep = normalize_wiktionary_prep(prep)
                        if prep:
                            uses.add((comparison_lemma, prep))
    return uses, lemmas


def get_dictionary_data(filename):
    with open(filename, encoding="utf-8") as infile:
        data = ast.literal_eval(infile.read())

    uses = set()
    lemmas = set()
    details = {}
    for entry in data:
        lemma = entry["lemma"].strip()
        lemmas.add(lemma)
        for prep_entry in entry.get("preps", []):
            for prep in re.split(r"\s*/\s*", prep_entry["prep"]):
                prep = " ".join(prep.split()).casefold()
                if prep and prep not in NON_PREPOSITION_CODES:
                    uses.add((lemma, prep))
                    details.setdefault((lemma, prep), []).append(
                        (entry.get("pos", []), prep_entry.get("sense", ""),
                         prep_entry.get("ex", []))
                    )
    return uses, lemmas, details


def get_sort_rank(use, lemma_order, dictionary_details):
    lemma, prep = use
    if lemma in lemma_order:
        return lemma_order[lemma]

    positions = dictionary_details[(lemma, prep)]
    is_verb = any(
        "v" in ([pos] if isinstance(pos, str) else pos)
        for pos, _sense, _examples in positions
    )
    if is_verb:
        if lemma.endswith("se"):
            related_lemma = lemma[:-2]
        elif lemma.endswith(("ar", "er", "ir")):
            related_lemma = lemma + "se"
        else:
            related_lemma = ""
        if related_lemma in lemma_order:
            return lemma_order[related_lemma]

    return len(lemma_order)


def main():
    parser = argparse.ArgumentParser(
        description="Find lemmas in DiLEA that are missing from wiktionary"
    )

    parser.add_argument("--wiki-forms", help="wiktionary allforms list (used to check for existing lemmas)", required=True)
    parser.add_argument("--drae-links", help="drae links list", required=True)
    parser.add_argument("--sortorder", type=Path, help="lemma frequency order")
    parser.add_argument("--lemmas", type=Path, help="lemma/id list")
    parser.add_argument("--ignore", help="lines to ignore")
    parser.add_argument("--limit", help="limit to first N lemmas", type=int, default=0)
    args = parser.parse_args()

    wiki_forms = AllForms.from_file(args.wiki_forms)
    drae_links, must_link_by_id = DraeFixer.load_links(args.drae_links)

    res = []
    res.append("\n<!--IGNORE (any items inside this comment block will be excluded from the report when this page is refreshed)")
    ignore_items = set()
    if args.ignore:
        with open(args.ignore) as infile:
            for line in infile:
                line = line.rstrip()
                res.append(line)
                m = re.match(r": \[\[(.*?)\]\]", line)
                if m:
                    ignore_items.add(m.group(1))
    res.append("-->")

    lemma_ids = {}
    with open(args.lemmas) as infile:
        for line in infile:
            lemma_id, lemma = line.strip().split("\t")
            lemma_ids[lemma] = lemma_id

    with open(args.sortorder) as infile:
        sorted_lemmas = [line.strip() for line in infile]

    res.append("""\
==Missing idioms==\
""")
    count = 0
    for lemma in sorted_lemmas:
        if lemma in ignore_items:
            continue

        if wiki_forms.has_lemma(lemma):
            continue

        lemma_id = lemma_ids[lemma]
        links = [f"[http://www.diccionariodilea.es/consulta?id={lemma_id} DiLEA]"]

        for i, target in enumerate(drae_links.get(lemma, []), start=1):
            link_id = must_link_by_id.get(target)
            url_target = f"https://dle.rae.es/{link_id}" if link_id else "https://dle.rae.es/" + urllib.parse.quote(target)
            if i == 1:
                i = ""
            links.append(f"[{url_target} DRAE{i}]")

        res.append(f": [[{lemma}]] ({', '.join(links)})")

        count += 1
        if args.limit and count >= args.limit:
            break

    res.insert(0,f"(top {count} idioms); sorted by frequency in Google Ngram corpus 1950-2019")
    for line in res:
        print(line)


if __name__ == "__main__":
    main()
