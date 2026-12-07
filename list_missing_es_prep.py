#!/usr/bin/python3

import argparse
import ast
import re
from pathlib import Path
import mwparserfromhell as mwparser

from enwiktionary_wordlist.all_forms import AllForms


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
        description="Compare Spanish +obj prepositions with DiccConsPrep data."
    )

    parser.add_argument("--allforms", help="wiktionary allforms list", required=True)
    parser.add_argument("--objs", help="wikisearch output")
    parser.add_argument("--json", default="DiccConsPrep.json", help="dictionary data")
    parser.add_argument("--sortorder", type=Path, help="lemma frequency order")
    parser.add_argument("--ignore", help="lines to ignore")
    parser.add_argument("--limit", help="limit to first N lemmas", type=int, default=0)
    args = parser.parse_args()

    wiki_forms = AllForms.from_file(args.allforms)

    res = []
    res.append("\n<!--IGNORE (any items inside this comment block will be excluded from the report when this page is refreshed)")
    ignore_items = set()
    if args.ignore:
        with open(args.ignore) as infile:
            for line in infile:
                line = line.rstrip()
                res.append(line)
                if line.startswith(";[["):
                    m = re.match(r";\[\[(.*?)\]\] (.*)", line)
                    if m:
                        ignore_items.add((m.group(1), m.group(2)))
    res.append("-->")


    wiktionary_uses, wiktionary_lemmas = get_wiktionary_data(args.objs)
    dictionary_uses, dictionary_lemmas, dictionary_details = get_dictionary_data(
        args.json
    )
    lemma_order = {}
    with args.sortorder.open(encoding="utf-8") as infile:
        for rank, line in enumerate(infile):
            lemma = line.strip()
            if lemma:
                lemma_order.setdefault(lemma, rank)

    wiktionary_only = {
        use for use in wiktionary_uses - dictionary_uses
        if use[0] in dictionary_lemmas
    }

    #print("Wiktionary uses missing from the dictionary:")
    #for lemma, prep in sorted(wiktionary_only):
    #    print(f"{lemma}\t{prep}")

    res.append("""\
Example {{tl|+obj}} uses:
:{{demo|fmt=i|<nowiki>{{+obj|es|:a<someone>}}</nowiki>}}
:{{demo|fmt=i|<nowiki>{{+obj|es|:a<something>}}</nowiki>}}
:{{demo|fmt=i|<nowiki>{{+obj|es|:con}}</nowiki>}}
:{{demo|fmt=i|<nowiki>{{+obj|es|:a/:con<to>|:de<about, of>}}</nowiki>}}
:{{demo|fmt=i|<nowiki>{{+obj|es|:de<about something>}}</nowiki>}}
:{{demo|fmt=i|<nowiki>{{+obj|es|:por/:como}}</nowiki>}}
:{{demo|fmt=i|<nowiki>{{+obj|es|:para<for>}}</nowiki>}}
:{{demo|fmt=i|<nowiki>{{+obj|es|:de(inf)<doing something>}}</nowiki>}}
:{{demo|fmt=i|<nowiki>{{+obj|es|:de<from> / :desde<from> + :a<to> / :para<to, toward> / :hacia<toward>}}</nowiki>}}

==Missing +obj senses==\
""")
    missing_uses = dictionary_uses - wiktionary_uses
    count = 0
    prev_lemma = None
    final_lemma = None
    for lemma, prep in sorted(
        missing_uses,
        key=lambda use: (
            get_sort_rank(use, lemma_order, dictionary_details), use[0], use[1]
        ),
    ):
        if final_lemma and lemma != final_lemma:
            break

        if lemma.endswith("rse") and (not wiki_forms.has_lemma(lemma)) and wiki_forms.has_lemma(lemma[:-2]):
            wiki_lemma = lemma[:-2]
        elif lemma.endswith("r") and (not wiki_forms.has_lemma(lemma)) and wiki_forms.has_lemma(f"{lemma}se"):
            wiki_lemma = lemma + "se"
        else:
            wiki_lemma = lemma

        if (wiki_lemma, prep) in ignore_items:
            continue

        if wiki_forms.has_lemma(f"{wiki_lemma} {prep}") or wiki_forms.has_lemma(f"{lemma} {prep}"):
            continue

        res.append(f";[[{wiki_lemma}#Spanish|{wiki_lemma}]] {prep}")
        for _pos, sense, examples in dictionary_details[(lemma, prep)]:
            if isinstance(examples, str):
                examples = [examples]
            if examples:
                res.append(f":{sense}: {' / '.join(examples)}")
            else:
                res.append(f":{sense}")

        if lemma != prev_lemma:
            count += 1
            if args.limit and count >= args.limit:
                final_lemma = lemma
            prev_lemma = lemma

    res.insert(0,f"(top {count} lemmas); sorted by lemma frequency in Google Ngram corpus 2010-2019")
    for line in res:
        print(line)


if __name__ == "__main__":
    main()
