import re
import sys

# I=missing_taxlink_fixes; FIX=missing_taxlinks; parallel -a $I --pipe-part -j 12 "cat > $I.split-{#}; ./scripts/wikifix --fix $FIX -file:$I.split-{#} --always; rm $I.split-{#}"


wikifix = {}

"""
wikifix['fix_name'] = {
    'mode': 'text'|'regex'|'function'
    'context': 'line'|'section'|'full_section'|'page'
    'fixes': [ (PATTERN, REPLACEMENT)|(TEXT, REPLACEMENT)|(FUNCTION, ARGS) ]
}

MODE can be 'text', 'regex', 'section', 'line', 'function'

  'text' - simple text search/replace
  'regex' - regex pattern search/replace
  'function' - replace the entire page with the result of a function

CONTEXT is used to specify exactly how the text or regex pattern
should match. If ommitted or empty, text will match anywhere on the page.
Not used when MODE is 'function'
Possible values are:

  'line' - must match an entire line
  'section' - must match an entire section (ignoring child section)
  'full_section' - must match an entire section (including child sections)
  'L2' - must match an entire L2 section
  'page' - must match the entire page

FIXES must be an array of 2-tuples
each fix will be applied in order to the page

if MODE is 'regex', then the tuple must be:
(PATTERN, REPLACEMENT)

if MODE is 'text', then the tuple must be:
(SEARCH, REPLACEMENT)

if MODE is 'function', then the tuple must be:
(fix_function, CUSTOM_PARAMS)
where fix_funciton is a function that will be called as
fix(page_text, page_title, summary, CUSTOM_PARAMS)
  where 'summary' is an empty array that, if populated,
  will be used in place of any other specified summary

"""

SPANISH_DATA = "../spanish_data"
DRAE_DATA = "../drae_data"

import os
NEWEST = max(f.name for f in os.scandir(SPANISH_DATA) if f.is_dir() and re.match(r"\d\d\d\d-\d\d-\d\d$", f.name))
NEWEST_DATA = os.path.join(SPANISH_DATA, NEWEST)

_fixers = {}
def get_fixer(cls, **kwparams):
    item = (cls, *kwparams)
    if item not in _fixers:
        _fixers[item] = cls(**kwparams)
    return _fixers[item]


import enwiktionary_sectionparser as sectionparser

from autodooz.fix_section_headers import SectionHeaderFixer
from autodooz.fix_section_levels import SectionLevelFixer
from autodooz.fix_section_order import SectionOrderFixer

def ele_cleanup(text, title, summary, options):
    entry = sectionparser.parse(text, title)
    if not entry:
        return text

    changes = entry.changelog
    if not changes:
        return text

    summary.append(entry.changelog)
    return str(entry)

def repeat_until_stable(function, text, title, summary, options):
    old_text = None
    loop = 0
    while text != old_text:
        old_text = text
        old_summary_len = len(summary)
        text = function(text, title, summary, options)
        loop += 1
        if loop > 4:
            print(summary)
            raise ValueError("loop", title)

#    if old_summary_len != len(summary):
#        raise ValueError(f"summary change but no text change on page {title}", summary)
    return text

def ele_cleanup(text, title, summary, options):
    header_fixer = get_fixer(SectionHeaderFixer)
    level_fixer = get_fixer(SectionLevelFixer)
    order_fixer = get_fixer(SectionOrderFixer)

    def _ele_fixes(text, title, summary, options):
        text = header_fixer.process(text, title, summary, options)
        text = repeat_until_stable(level_fixer.process, text, title, summary, options)
        text = order_fixer.process(text, title, summary, options)
        return text

    text = repeat_until_stable(_ele_fixes, text, title, summary, options)
    return text

wikifix['cleanup_sections'] = {
    'mode': 'function',
    "fixes": [(ele_cleanup, None)],
}

def misnamed_further_reading(text, title, summary, options):
    header_fixer = get_fixer(SectionHeaderFixer)
    return header_fixer.process(text, title, summary, {"fix_misnamed_further_reading": True})

wikifix['misnamed_further_reading'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(misnamed_further_reading, None)],
    "post-fixes": [(ele_cleanup, None)],
}


def misnamed_ety(text, title, summary, options):
    header_fixer = get_fixer(SectionHeaderFixer)
    return header_fixer.process(text, title, summary, {"fix_misnamed_etymology": True})

wikifix['misnamed_ety'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(misnamed_ety, None)],
    "post-fixes": [(ele_cleanup, None)],
}


def misnamed_pronunciation(text, title, summary, options):
    header_fixer = get_fixer(SectionHeaderFixer)
    return header_fixer.process(text, title, summary, {"fix_misnamed_pronunciation": True})

wikifix['misnamed_pronunciation'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(misnamed_pronunciation, None)],
    "post-fixes": [(ele_cleanup, None)],
}

def empty_sections(text, title, summary, options):
    header_fixer = get_fixer(SectionHeaderFixer)
    return header_fixer.process(text, title, summary, {"remove_empty": True})

wikifix['empty_sections'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(empty_sections, None)],
    "post-fixes": [(ele_cleanup, None)],
}

from autodooz.fix_references import ReferenceFixer
def references(text, title, summary, options):
    fixer = get_fixer(ReferenceFixer)
    return fixer.process(text, title, summary)

wikifix['references'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(references, None)],
    "post-fixes": [(ele_cleanup, None)],
}



from autodooz.fix_fr_tlfi import fr_add_tlfi
wikifix['add_tlfi'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fr_add_tlfi, None)],
    "post-fixes": [(ele_cleanup, None)],
}

#import autodooz.list_bad_parents as badparents
#wikifix['abandon_children'] = {
#    'mode': 'function',
#    "pre-fixes": [(ele_cleanup, None)],
#    "fixes": [(badparents.process, None)]
#}


from autodooz.fix_t9n import T9nFixRunner
def wikifix_t9n(text, title, summary, options):
    fixer = get_fixer(T9nFixRunner, **options)
    return fixer.cleanup_tables(text, title, summary)

wikifix['fix_t9n'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(wikifix_t9n, {"allforms": f"{SPANISH_DATA}/es_allforms.csv"})],
    "post-fixes": [(ele_cleanup, None)],
}

from autodooz.fix_es_drae import DraeFixer
def es_drae_wrong(text, title, summary, options):
    fixer = get_fixer(DraeFixer, **options)
    return fixer.fix_wrong_drae(text, title, summary)

wikifix['es_drae_wrong'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(es_drae_wrong, { "link_filename": f"{DRAE_DATA}/drae.links" })],
    "post-fixes": [(ele_cleanup, None)],
}

def es_drae_missing(text, title, summary, options):
    fixer = get_fixer(DraeFixer, **options)
    return fixer.fix_missing_drae(text, title, summary)

wikifix['es_drae_missing'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(es_drae_missing, { "link_filename": f"{DRAE_DATA}/drae.links" })],
    "post-fixes": [(ele_cleanup, None)],
}

#from autodooz.fix_es_forms import FixRunner
#def es_add_forms(text, title, summary, options):
#    fixer = get_fixer(FixRunner, **options)
#    return fixer.add_forms(text, title, summary)

#wikifix['es_add_forms'] = {
#    'mode': 'function',
#    "pre-fixes": [(ele_cleanup, None)],
#    "fixes": [(es_add_forms, {
#        "lang_id": "es",
#        "allforms": f"{SPANISH_DATA}/es_allforms.csv",
#        "wordlist": f"{SPANISH_DATA}/es-en.data",
#        })],
#    "post-fixes": [(ele_cleanup, None)],
#}
#
#def es_replace_forms(text, title, summary, options):
#    fixer = get_fixer(FixRunner, **options)
#    return fixer.replace_pos(text, title, options["pos"], summary)
#
#wikifix['es_replace_pos'] = {
#    'mode': 'function',
#    "pre-fixes": [(ele_cleanup, None)],
#    "fixes": [(es_replace_forms, {
#        "lang_id": "es",
#        "allforms": f"{SPANISH_DATA}/es_allforms.csv",
#        "wordlist": f"{SPANISH_DATA}/es-en.data",
#        "pos": ["v", "n", "adj", "part"],
#        })],
#    "post-fixes": [(ele_cleanup, None)],
#}
#

from autodooz.merge import MergeRunner
#import autodooz.fix_pt_verbs

#def pt_merge_verbs(text, title, summary, options):
#    fixer = get_fixer(MergeRunner, **options)
#    return fixer.merge_pages(text, title, summary, options)
#
#wikifix['pt_merge_verbs'] = {
#    'mode': 'function',
#    "pre-fixes": [(ele_cleanup, None)],
#    "fixes": [(pt_merge_verbs, {
#        "pages": "split_verbs",
#        })],
#    "post-fixes": [(ele_cleanup, None)],
#}

from autodooz.fix_bare_quotes import QuoteFixer
def fix_bare_quotes(text, title, summary, options):
    fixer = get_fixer(QuoteFixer)
    return fixer.process(text, title, summary)

wikifix['bare_quotes'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_bare_quotes, None)],
    "post-fixes": [(ele_cleanup, None)],
}

#from autodooz.fix_es_form_overrides import OverrideFixer
#def es_form_overrides(text, title, summary, options):
#    fixer = get_fixer(OverrideFixer)
#    return fixer.process(text, title, summary)
#
#wikifix['es_form_overrides'] = {
#    'mode': 'function',
#    "pre-fixes": [(ele_cleanup, None)],
#    "fixes": [(es_form_overrides, None)],
#    "post-fixes": [(ele_cleanup, None)],
#}

from autodooz.fix_list_to_col import ListToColFixer
def fix_list_to_col(text, title, summary, options):
    fixer = get_fixer(ListToColFixer)
    return fixer.process(text, title, summary, options)

wikifix['list_to_col'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_list_to_col, {
        "lang_ids": ["cs", "es", "mt", "pl", "zlw-opl"],
        "sections": ["Derived terms", "Related terms"],
        })],
    "post-fixes": [(ele_cleanup, None)],
}


#from autodooz.fix_misnamed_section import MisnamedSection
#def fix_misnamed_section(text, title, summary, options):
#    fixer = get_fixer(MisnamedSection)
#    return fixer.process(text, title, summary, options)
#
#_conj_not_conjugation = [ "lad", "sco", "ms", "vi", "tyz", "syc", "xum", "ase", "raj", "lo", "uz", "khb", "lif", "sd", "nan" ]
#_inflection = [ "grc", "fy", "dum", "vot", "hit" ]
#
#_non_conjugation_conj = _conj_not_conjugation + _inflection
#_non_declension_decl = _non_conjugation_conj
#
#_inflection_to_conj = ["da", "lv", "sw", "la", "yi", "eo", "li", "ofs", "nn", "bg", "tr", "sq", "odt",
#        "he", "id", "de", "ur", "ar", "it", "es", "tg", "mt", "ia", "ang", "io", "hi", "kl", "ks", "tl",
#        "az", "ru", "bo", "ta", "ne", "akk", "stq", "pa", "kpv", "pt"
#        ]
#_inflection_to_decl = _inflection_to_conj
#
#_pron_templates = [ "IPA", r"[a-z]+-IPA", "r[a-z]+-pr", "hyphenation", "hyph" ]
#_ety_templates = [ "bor", r"bor\+", "bor-lite", "borrowed", "cognate", "cog", "cog-lite", "coinage", "coin", "coined", "compound", "com", "com+", "contraction", "contr", "derived", "der", "der\+", "der-lite", "etydate",  "false cognate", "genericized trademark", "gentrade", "hyperthesis", "inh", r"inh\+", "inh-lite", "inherited", "initialism", "internationalism", "internat", "lit", "metathesis", "named-after", "nominalization", "noncognate", "noncog", "ncog", "nc", "nonlemma", "nl", "onomatopoeic", "onom", "piecewise doublet", "pseudo-acronym", "pseudo-loan", "pl", "surface analysis", "surf", "transliteration", "translit", "uncertain", "unc", "undefined derivation", "uder", "der\?", "unknown", "unk", "word", "affix", "af", "pre", "prefix", "suffix", "suf", "compound", "com", "confix", "con" ]
#_desc_templates = [ "desc", "descendant" ]
#wikifix['misnamed_section'] = {
#    'mode': 'function',
#    "pre-fixes": [(ele_cleanup, None)],
#    "fixes": [(fix_misnamed_section, {
#        "patterns": {
#            #"{{\s*(" + "|".join(_pron_templates) + ")\s*([\|}]|$)": "Pronunciation",
#
## fix all inflections except explicitly disallowed
##            "{{\s*((?!(" + "|".join(_non_conjugation_conj) + "))[a-z]+-conj)\s*([\|}]|$)": "Conjugation",
##            "{{\s*((?!(" + "|".join(_non_declension_decl) + "))[a-z]+-decl)\s*([\|}]|$)": "Declension",
## fix only inflections that are explicitly allowed
##            "{{\s*((" + "|".join(_inflection_to_conj) + ")-conj)\s*([\|}]|$)": "Conjugation",
##            "{{\s*((" + "|".join(_inflection_to_decl) + ")-decl)\s*([\|}]|$)": "Declension",
#
##            "{{\s*(" + "|".join(_ety_templates) + ")\s*([\|}]|$)": "Etymology",
##            "{{\s*(" + "|".join(_desc_templates) + ")\s*([\|}]|$)": "Descendants",
#        }
#        })],
#    "post-fixes": [(ele_cleanup, None)],
#}

#from autodooz.nym_sections_to_tags import NymSectionToTag
#simple_nym_fixes = [ #{
#    "autofix",
#    "automatch_sense",
#    "automatch_nymsection_outside_word",
#    "automatch_nymsection_outside_pos",
#    "using_gloss_as_qualifier",
##    "long_nymline",
##    "autofix_bad_nymline",
#    "pos_has_multiple_words",
#    "autofix_gloss_has_quotes",
#    "autofix_skip_duplicate_values",
#    "unexpected_section",
#    "autofix_nymsection_has_subsections",
#    "autofix_gloss_as_sense",
#    "autofix_parenthetical_as_sense",
#    "both_nym_line_and_section",
#    "duplicate_section",
##    "nymsection_matches_multiple_pos",
##    "nymsense_matches_no_defs",
##    "partial_fix",
#    "link_wrong_lang",
#    "link_is_multi_brackets",
#] #}

#def _fix_nyms(text, title, summary, options, fixes):
#    fixer = get_fixer(NymSectionToTag, **options)
#    return fixer.process(text, title, summary, fixes)

#def fix_simple_nyms(text, title, summary, options):
#    return _fix_nyms(text, title, summary, options, simple_nym_fixes)

#def fix_all_nyms(text, title, summary, options):
#    return _fix_nyms(text, title, summary, options, ["all"])

#wikifix['es_simple_nyms'] = {
#    'mode': 'function',
#    "pre-fixes": [(ele_cleanup, None)],
#    "fixes": [(fix_simple_nyms, {
#        "lang_id": "es",
#        "wordlist": f"{SPANISH_DATA}/es-en.data",
#        })],
#    "post-fixes": [(ele_cleanup, None)],
#}

## Not safe to run automatically
#wikifix['es_all_nyms'] = {
#    'mode': 'function',
#    "pre-fixes": [(ele_cleanup, None)],
#    "fixes": [(fix_all_nyms, {
#        "lang_id": "es",
#        "wordlist": f"{SPANISH_DATA}/es-en.data",
#        })],
#    "post-fixes": [(ele_cleanup, None)],
#}


from autodooz.fix_quote_with_bare_passage import QuoteFixer as QPassFixer
def fix_quote_with_bare_passage(text, title, summary, options):
    fixer = get_fixer(QPassFixer, **options)
    return fixer.process(text, title, summary, options)

wikifix['quote_with_bare_passage'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_quote_with_bare_passage, {
        "template_data": os.path.join(NEWEST_DATA, "template_data.json"),
        "redirects": os.path.join(NEWEST_DATA, "redirects.tsv"),
        })],

    "post-fixes": [(ele_cleanup, None)],
}


from autodooz.fix_bare_ux import BareUxFixer
def fix_bare_ux(text, title, summary, options):
    fixer = get_fixer(BareUxFixer)
    return fixer.process(text, title, summary, options)

wikifix['bare_ux'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_bare_ux, None)],
    "post-fixes": [(ele_cleanup, None)],
}


from autodooz.fix_sense_bylines import BylineFixer
def fix_sense_bylines(text, title, summary, options):
    fixer = get_fixer(BylineFixer)
    return fixer.process(text, title, summary, options)

wikifix['sense_bylines'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_sense_bylines, None)],
    "post-fixes": [(ele_cleanup, None)],
}

from autodooz.fix_pronunciation import PronunciationFixer
def fix_pronunciation(text, title, summary, options):
    fixer = get_fixer(PronunciationFixer)
    return fixer.process(text, title, summary, options)

wikifix['pronunciation'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_pronunciation, None)],
    "post-fixes": [(ele_cleanup, None)],
}




import mwparserfromhell as mwparser
def fix_polish_etydate(text, title, summary, options):
    wikt = sectionparser.parse(text, title)
    if not wikt:
        return text

    for l2 in wikt.ifilter_sections(matches="Polish", recursive=False):
        for section in l2.ifilter_sections(matches="Etymology", recursive=False):
            for idx, wikiline in enumerate(section.content_wikilines):
                if "etydate" not in wikiline:
                    continue
                if not re.search(r"(R:zlw-opl:SPJSP|R:zlw-opl:SSP1953|\{\{inh[+]?\\s*|\s*pl\s*\|\s*zlw-opl)", wikiline):
                    continue

                wiki = mwparser.parse(wikiline)
                templates = map(str, wiki.filter_templates(matches="etydate", recursive=False))
                for old in templates:
                   wikiline = wikiline.replace(old, "").rstrip()
                   wikiline = wikiline.replace(old, "").lstrip(". ")
                   wikiline = wikiline.replace(". .", ".")
                   wikiline = wikiline.replace(".  ", ". ")
                   wikiline = wikiline.replace("  .", " .")

                section.content_wikilines[idx] = wikiline

    new = str(wikt)
    if new != text:
        summary.append("/* Polish */ remove {{etydate}} from Polish lemmas inherited from Old Polish (per request)")
    return new

wikifix['polish_etydate'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_polish_etydate, None)],
    "post-fixes": [(ele_cleanup, None)],
}

def fix_polish_refs(text, title, summary, options):
    print("scanning", title)

    wikt = sectionparser.parse(text, title)
    if not wikt:
        return text

    for l2 in wikt.ifilter_sections(matches="Polish", recursive=False):
        for section in l2.ifilter_sections(matches="References"):
            remove = []
            for idx, wikiline in enumerate(section.content_wikilines):
                if re.match(r"[#:*]+\s*{{\s*(R:pl:NFJP|R:pl:NFJP)[^}]*}}\s*$", wikiline):
                    remove.append(idx)

            for idx in reversed(remove):
                del section.content_wikilines[idx]

    new = str(wikt)
    if new != text:
        summary.append("/* Polish */ removed {{R:pl:NFJP}} from Polish references (per request)")
    return new

wikifix['polish_refs'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_polish_refs, None)],
    "post-fixes": [(ele_cleanup, None)],
}

wikifix['empty_wikiline'] = {
    'mode': 'regex',
    'context': 'none',
    'fixes': [ ('^[#*:]+[ ]*(\n|$)', '') ],
}

from autodooz.fix_rq_template import RqTemplateFixer
def fix_rq_template(text, title, summary, options):
    fixer = get_fixer(RqTemplateFixer, **options)
    return fixer.process(text, title, summary, options)

wikifix['rq_template'] = {
    'mode': 'function',
    "fixes": [(fix_rq_template, {"bad_template_file": None})],
}

from autodooz.fix_r_template import RTemplateFixer
def fix_r_template(text, title, summary, options):
    fixer = get_fixer(RTemplateFixer, **options)
    return fixer.process(text, title, summary, options)

wikifix['r_template'] = {
    'mode': 'function',
    "fixes": [(fix_r_template, {"bad_template_file": None})],
}

from autodooz.fix_r_template import remove_urlencode as _remove_urlencode
def remove_urlencode(text, title, summary, options):

    if ":" in title:
        return text

    if "cite-web" not in text or "urlencode" not in text:
        return text

    wiki = mwparser.parse(text)
    replacements = []
    for old in map(str, wiki.filter_templates(matches="cite-web", recursive=True)):
        if "urlencode" not in old:
            continue
        new = _remove_urlencode(old)
        if not new or new == old:
            continue
        replacements.append((old, new))

    if not replacements:
        return text

    for old, new in replacements:
        text = text.replace(old, new)

    summary.append(f"cite-web: removed urlencode")
    return text

wikifix['remove_urlencode'] = {
    'mode': 'function',
    "fixes": [(remove_urlencode, None)]
}

def normalize_editors(text, title, summary, options):

#    if "{{#invoke:quote" not in text:
#        print("NO INVOKE", title)
#        return text

    wiki = mwparser.parse(text)

    replacements = []
    for t in wiki.filter_templates(recursive=False):
        if not t.has("editors"):
            continue
        old = str(t)

        editors = []
        p = t.get("editors")

        value = str(p.value)
        value = value.replace(" and ", ";")
        value = value.replace(" & ", ";")
        value = re.sub(r"\s*et al\.?$", "; et al.", value)
        eol = re.search(r"((?:<!--)?\s*)(?:-->)?\s*$", value).group(0)
        value = value.removesuffix(eol)
        for name in value.split(";"):
            name = name.strip()
            if not name:
                continue
            #print("name", name)
            if "," in name:
                if not name.count(",") == 1:
                    print(title, "unhandled name", [name])
                    return text

                last, first = map(str.strip, name.split(","))
                if first in ["M.D", "M.D.", "senior", "Jr", "MD", "PhD", "MSW", "JD", "II", "III", "IV", "Sr", "esq"]:
                    editors.append(name)

                # probably two names with a comma instead of a semicolon
                elif " " in first and " " in last:
                    editors.append(last)
                    editors.append(first)
                else:
                    editors.append(f"{first} {last}")
            else:
                editors.append(name)

        p.value = "; ".join(editors) + eol
        new = str(t)
        replacements.append((old, new))

    if not replacements:
        print("NO REPLACEMENTS", title)
        return text

    for old, new in replacements:
        text = text.replace(old, new)

    summary.append(f"editors= normalized Last, First to First Last with semicolon separator")
    return text

wikifix['normalize_editors'] = {
    'mode': 'function',
    "fixes": [(normalize_editors, None)]
}




from autodooz.fix_bad_rq_params import RqParamFixer
def fix_rq_params(text, title, summary, options):
    fixer = get_fixer(RqParamFixer, **options)
    return fixer.process(text, title, summary, options)

wikifix['rq_params'] = {
    'mode': 'function',
    "fixes": [(fix_rq_params, {"template_data": os.path.join(NEWEST_DATA, "templates.json")})],
    "post-fixes": [(ele_cleanup, None)],
}

from autodooz.fix_punc_refs import fix_punc_refs
wikifix['punc_refs'] = {
    'mode': 'function',
    "fixes": [(fix_punc_refs, None)],
}

from autodooz.fix_bad_template_params import ParamFixer
def fix_bad_template_params(text, title, summary, options):
    fixer = get_fixer(ParamFixer, **options)
    return fixer.process(text, title, summary, options)

wikifix['bad_template_params'] = {
    'mode': 'function',
    "fixes": [(fix_bad_template_params, {
        "template_data": os.path.join(NEWEST_DATA, "template_data.json"),
        "redirects": os.path.join(NEWEST_DATA, "redirects.tsv"),
        "allpages": os.path.join(NEWEST_DATA, "enwikt.pages"),
        })],
}

def fix_unbalanced_delim(entry_text, entry_title, summary, options):

    print("SCANNING", entry_title)

    if "==Navajo==" in entry_text:
        return entry_text

#    delims = [("[[", "]]")]
#    delims = [("]]", "[[")]
    #delims = [("[", "]")]
    #delims = [("]", "[")]
    #delims = [("{", "}")]
    #delims = [("}", "{")]

    # Strip <nowiki>, <math>, <score> and HTML comments
#    text = re.sub(r"<\s*nowiki\s*>.*?<\s*/\s*nowiki\s*>", "", entry_text, flags=re.DOTALL)
#    text = re.sub(r"<\s*math\s*>.*?<\s*/\s*math\s*>", "", text, flags=re.DOTALL)
#    text = re.sub(r"<\s*score\s*?(\s[^>]*)?>.*?<\s*/\s*score\s*>", "", text, flags=re.DOTALL)
#    text = re.sub("<!--.*?-->", "", text, flags=re.DOTALL)


    #fix = "add"
    #fix = "remove"


    delims = [("[", "]"), ("{", "}")]

    text = entry_text
    entry = sectionparser.parse(entry_text, entry_title)
    if not entry:
        print("no entry", entry_title)
        return entry_text

    for section in entry.filter_sections():
        text = section.content_text
        for fix in ["add", "remove"]:
            for opener, closer in delims:
                fix_delims(section, summary, opener, closer, fix)

    if not summary:
        return entry_text

    return str(entry)


def fix_delims(section, summary, opener, closer, fix):
    text = str(section)
    open_count = text.count(opener)
    close_count = text.count(closer)
    if open_count != close_count:
        print("mismatched count", section.title, fix, open_count, close_count)

    if open_count and close_count:
        print("checking lines")

        for idx, wikiline in enumerate(section.content_wikilines):
            open_count = wikiline.count(opener)
            close_count = wikiline.count(closer)
            if open_count == close_count or "&#" in wikiline:
                continue

            if fix == "remove":
                if open_count>1 and close_count == open_count + 1 and "&#" not in wikiline:
                #if close_count%2 and open_count == close_count + 1:
                    print("mismatched count", wikiline, open_count, close_count)

                    #new_wikiline = re.sub("(.*)" + re.escape(closer), r"\1" + closer*2, wikiline)

                    #stripped = wikiline.lstrip("#*:").strip()
                    #if not (stripped.startswith(opener*2) and stripped.endswith(closer*3)):
                    #    continue


                    if opener*3 not in wikiline and opener*2 in wikiline and closer*3 in wikiline and closer*4 not in wikiline:
                        new_wikiline = wikiline.replace(closer*3, closer*2)
                    else:
                        continue
                    """

                    elif "]]" + closer in wikiline and "]]" + closer*2 not in wikiline:
                        new_wikiline = wikiline.replace("]]" + closer, "]]")

                    elif "}}" + closer in wikiline and "}}" + closer*2 not in wikiline:
                        new_wikiline = wikiline.replace("}}" + closer, "}}")

                    elif " " + closer in wikiline and " " + closer*2 not in wikiline:
                        new_wikiline = wikiline.replace(" " + closer, " ")

                    elif "|" + closer in wikiline and "|" + closer*2 not in wikiline:
                        new_wikiline = wikiline.replace("|" + closer, "|")

                    elif closer + "|" in wikiline and closer*2 + "|" not in wikiline:
                        new_wikiline = wikiline.replace(closer + "|", "|")

                    """

                    summary.append(f"removed stray {closer} (manually reviewed)")
                    section.content_wikilines[idx] = new_wikiline

                if close_count>1 and open_count == close_count + 1 and "&#" not in wikiline:

                    if closer*3 not in wikiline and closer*2 in wikiline and opener*3 in wikiline and opener*4 not in wikiline:
                        new_wikiline = wikiline.replace(opener*3, opener*2)
                    else:
                        continue

                    summary.append(f"removed stray {closer} (manually reviewed)")
                    section.content_wikilines[idx] = new_wikiline


            elif fix == "add" and close_count and open_count == close_count + 1:
                pattern = "(" + re.escape(opener)*2 + r"[\w |]+" + re.escape(closer) + r")(?!" + re.escape(closer) + ")"
                print(pattern)
                new_wikiline = re.sub( pattern, r"\1" + closer, wikiline )
                print(new_wikiline)
                if new_wikiline == wikiline:
                    continue
                summary.append(f"added missing {closer} (manually reviewed)")
                section.content_wikilines[idx] = new_wikiline

            elif fix == "add" and close_count and open_count == close_count - 1:
                print("XXX`:")
                pattern = "(?<!" + re.escape(opener) + ")(" + re.escape(opener) + r"[\w |]+" + re.escape(closer)*2 + r")(?!" + re.escape(closer) + ")"
                print(pattern)
                new_wikiline = re.sub( pattern, opener + r"\1", wikiline )
                if new_wikiline == wikiline:
                    continue
                summary.append(f"added missing {opener} (manually reviewed)")
                section.content_wikilines[idx] = new_wikiline



wikifix['unbalanced_delim'] = {
    'mode': 'function',
    "fixes": [(fix_unbalanced_delim, None)],
}

from autodooz.fix_missing_taxlinks import MissingTaxlinkFixer
def fix_missing_taxlinks(text, title, summary, options):
    fixer = get_fixer(MissingTaxlinkFixer, **options)
    return fixer.process(text, title, summary, options)

wikifix['missing_taxlinks'] = {
    'mode': 'function',
    #"fixes": [( fix_missing_taxlinks, {"local": os.path.join(NEWEST_DATA, "local_taxons.tsv"), "external": os.path.join(NEWEST_DATA, "external_taxons.tsv"), "profile": "paranoid"} )],
    #"fixes": [( fix_missing_taxlinks, {"local": os.path.join(NEWEST_DATA, "local_taxons.tsv"), "external": os.path.join(NEWEST_DATA, "external_taxons.tsv"), "profile": "wikitext_only"} )],
    #"fixes": [( fix_missing_taxlinks, {"local": os.path.join(NEWEST_DATA, "local_taxons.tsv"), "external": os.path.join(NEWEST_DATA, "external_taxons.tsv"), "profile": "wikitext_and_special_links"} )],
    #"fixes": [( fix_missing_taxlinks, {"local": os.path.join(NEWEST_DATA, "local_taxons.tsv"), "external": os.path.join(NEWEST_DATA, "external_taxons.tsv"), "profile": "wikitext_and_links"} )],
    #"fixes": [( fix_missing_taxlinks, {"local": os.path.join(NEWEST_DATA, "local_taxons.tsv"), "external": os.path.join(NEWEST_DATA, "external_taxons.tsv"), "profile": "safest_templates"} )],
    #"fixes": [( fix_missing_taxlinks, {"local": os.path.join(NEWEST_DATA, "local_taxons.tsv"), "external": os.path.join(NEWEST_DATA, "external_taxons.tsv"), "rename_local_taxlinks": True} )],
    "fixes": [( fix_missing_taxlinks, {"local": os.path.join(NEWEST_DATA, "local_taxons.tsv"), "external": os.path.join(NEWEST_DATA, "external_taxons.tsv")} )],
    "post-fixes": [(ele_cleanup, None)],
}


from autodooz.dump_templates import ALLOWED_INVOKE
def add_param_checking(text, title, summary, options):
    if not title.startswith("Template:"):
        print("Skipping, does not start Template:")
        return text

    if "REDIRECT" in text:
        print(f"Skipping {title}, is REDIRECT")
        return text

    if not text:
        print(f"Skipping {title}, is EMPTY")
        return text

    short_title = title.removeprefix("Template:")
    if short_title.endswith("-lite") \
        or short_title.endswith("/args") \
        or short_title.startswith("list:") \
        or short_title in ["tt+", "tt", "see-temp", "t-needed", "w", "taxlink", "vern", "der-bottom"]:
            print("Skipping, excluded title", title)
            return text


    warn_or_error = "error" if options.get("fail") == "error" else "warn"
    check = "{{#invoke:checkparams|" + warn_or_error + "}}"

    if "{#invoke:checkparams|error" in text:
        return text

    if "{#invoke:checkparams|warn" in text:
        if warn_or_error == "error":
            summary.append(f"checkparam: use error instead of warning")
            return text.replace("{#invoke:checkparams|warn", "{#invoke:checkparams|error")
        else:
            return text

    #return text

    invokes = [m.group(1).strip() for m in re.finditer("{{#invoke:(.*?)[|}]", text, re.DOTALL)]
    unhandled = [i for i in invokes if i not in ALLOWED_INVOKE]

    if unhandled:
        print("Skipping, uses unhandled #invoke", unhandled)
        return text

    if "{#invoke:quote" in text:
        return text



    if warn_or_error == "warn":
        summary.append(f"Added parameter checking [[Category:Pages using invalid parameters when calling Template:{short_title}]]")
    else:
        summary.append(f"Added parameter checking")

    # use includeonly tags when other parts of the template use incluedonly
    if re.match(r"<\s*onlyinclude\s*>", text):
        check = "<onlyinclude>" + check + "</onlyinclude>"

    comment = "<!-- Validate template parameters"

    # tables break if there's a closing html comment on the same line
    if text.startswith("{|"):
        end = " -->\n"
    else:
        end = "\n-->"

    return check + comment + end + text


_site = None
def save_page(entry_text, entry_title, commit_message):
    global _site
    if not _site:
        _site = pywikibot.Site()

    wiki_page = pywikibot.Page(_site, entry_title)
    if wiki_page.text != entry_text:
        wiki_page.text = entry_text
        print(f"saving {entry_title}", file=sys.stderr)
        wiki_page.save(commit_message)

def add_param_tracking_category(page_title, *args):
    page = f"Category:Pages using invalid parameters when calling {page_title}"
    save_page("{{auto cat}}", page, "Created tracking category")

_existing_lang_cats = set()
from autodooz.sections import ALL_LANG_IDS
def add_template_lang_category(page_title, *args):
    global _site
    if not _site:
        _site = pywikibot.Site()

    def get_lang_name(template_name):
        template_name = template_name.removeprefix("Template:")

        if template_name.startswith("R:"):
            template_name = template_name.removeprefix("R:").replace(":", "-", 1)

        possible_lang_id = re.match("^([a-z][a-z][a-z]?-[a-z]{3})-", template_name)
        lang_name = None
        if possible_lang_id:
            lang_name = ALL_LANG_IDS.get(possible_lang_id.group(1))
        if not lang_name:
            possible_lang_id = re.match("^([a-z][a-z][a-z]?)-", template_name)
        if possible_lang_id:
            lang_name = ALL_LANG_IDS.get(possible_lang_id.group(1))
        if not lang_name:
            lang_name = "general use"
        return lang_name

    lang_name = get_lang_name(page_title)
    if lang_name in _existing_lang_cats:
        return

    page = f"Category:Pages using invalid parameters when calling {lang_name} templates"
    save_page("{{auto cat}}", page, "Created tracking category")
    _existing_lang_cats.add(lang_name)

def add_param_tracking_categories(page_obj, *args):
    page_title = page_obj.title()
    add_template_lang_category(page_title)
    add_param_tracking_category(page_title)

wikifix['add_checkparam_warn'] = {
    'mode': 'function',
    "fixes": [(add_param_checking, {"fail": "warn"})],
    'post_save_callback': add_param_tracking_categories
}

wikifix['add_checkparam_error'] = {
    'mode': 'function',
    "fixes": [(add_param_checking, {"fail": "error"})],
}

def add_checkparam_cats(text, title, summary, options):

    if not title.startswith("Template:"):
        print("Skipping, does not start Template:")
        return text

    if "REDIRECT" in text:
        print("Skipping, is REDIRECT")
        return text

    if "{#invoke:checkparams|warn" in text:
        add_template_lang_category(title)
        add_param_tracking_category(title)

    return text

wikifix['add_checkparam_cats'] = {
    'mode': 'function',
    "fixes": [(add_checkparam_cats, None)],
}







from autodooz.fix_bad_template_brackets import BracketFixer
def fix_bad_template_brackets(text, title, summary, options):
    fixer = get_fixer(BracketFixer, **options)
    return fixer.process(text, title, summary, options)

wikifix['bad_template_brackets'] = {
    'mode': 'function',
    "fixes": [(fix_bad_template_brackets, {})],
    "post-fixes": [(ele_cleanup, None)],
}

from autodooz.fix_cite_templates import CiteFixer
def fix_cite_templates(text, title, summary, options):
    fixer = get_fixer(CiteFixer, **options)
    return fixer.process(text, title, summary, options)

wikifix['cite_templates'] = {
    'mode': 'function',
    "fixes": [(fix_cite_templates, {})],
}


from autodooz.fix_template import fix_templates

ETY_DEF_TEMPLATES = [
    ("causative of", "causative"),
    ("clipping of", "clipping"),
    ("initialism of", "initialism"),
    ("contraction of", "contraction"),
    ("acronym of", "acronym"),
    ("ellipsis of", "ellipsis"),
    ("syncopic form of", "syncopic form"),
    ("apocopic form of", "apocopic form"),
    ("aphetic form of", "aphetic form"),
]

wikifix['ety_templates'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {
                "section":"Etymology",
                "templates":
                    [  {"template":{
                        "name": def_name,
                        },
                        "changes":[
                          {"action":["rename_template",ety_name],"summary":f"renamed to '{ety_name}' inside Etymology section"},
                        ]}
                        for def_name, ety_name in ETY_DEF_TEMPLATES
                    ]
            },
            {
                "section":"Etymology",
                "templates":
                    [  {"template":{
                        "name": ety_name,
                        "regex": """^[^=?,;:.!"']+$""",
                        "context_regex": "{{TMPL}}$",
                        },
                        "changes":[
                          {"action":["regex_sub", "{{TMPL}}$", "{{TMPL}}."],"summary":f"appended ."},
                        ]}
                        for def_name, ety_name in ETY_DEF_TEMPLATES
                    ]
            },
        ]
    )]
}


wikifix['add_noi'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            { "section":"References","templates":[
                {"template":{"name":name, "context_regex": r"^(?!.*([|]\s*i*=\s*)).*$"},"changes":[{"action":["add","noi","1"],"summary":"added noi=1"}]}
                for name in [
                    "R:Animal Diversity Web", "R:TPL", "R:GRIN", "R:NCBI", "R:EOL", "R:COL", "R:ITIS", "R:Fossilworks", "R:PaleoDB", "R:POWO", "R:Tropicos",
                    "R:APWeb", "R:WoRMS", "R:TOL", "R:AnimalBase", "R:COLTax", "R:IRMNG", "R:Mammals", "R:MycoBank", "R:ICTV", "R:GTDB",
                     # Add all other templates here, should get noi= when adding noi= to other templates
                     "R:Brassibase", "R:LPSN", "R:USDA Plants", "R:AlgaeBasetax", "R:AmphibiaWebsp", "R:BugGuide", "R:EPPO", "R:FNA",
                     "R:GRIN species", "R:Gymnosperms", "R:ION", "R:IONq", "R:IUCN", "R:APWeb", "R:AviBase", "R:Fishbase", "R:AnimalDiversityWeb"
                ]
            ]},
            { "section":"Further reading","templates":[
                {"template":{"name":name, "context_regex": r"^(?!.*([|]\s*i*=\s*)).*$"},"changes":[{"action":["add","noi","1"],"summary":"added noi=1"}]}
                for name in [
                    "R:Animal Diversity Web", "R:TPL", "R:GRIN", "R:NCBI", "R:EOL", "R:COL", "R:ITIS", "R:Fossilworks", "R:PaleoDB", "R:POWO", "R:Tropicos",
                    "R:APWeb", "R:WoRMS", "R:TOL", "R:AnimalBase", "R:COLTax", "R:IRMNG", "R:Mammals", "R:MycoBank", "R:ICTV", "R:GTDB",
                     # Add all other templates here, should get noi= when adding noi= to other templates
                     "R:Brassibase", "R:LPSN", "R:USDA Plants", "R:AlgaeBasetax", "R:AmphibiaWebsp", "R:BugGuide", "R:EPPO", "R:FNA",
                     "R:GRIN species", "R:Gymnosperms", "R:ION", "R:IONq", "R:IUCN", "R:APWeb", "R:AviBase", "R:Fishbase", "R:AnimalDiversityWeb"
                ]
            ]},
        ]
    )]
}




wikifix['remove_i'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            { "page":"*","templates":[
                {"template":{"name":name, "regex": r"i=1"},"changes":[{"action":["remove","i"],"summary":"removed i="}]}
                for name in [
                    "R:Animal Diversity Web", "R:TPL", "R:GRIN", "R:NCBI", "R:EOL", "R:COL", "R:ITIS", "R:Fossilworks", "R:PaleoDB", "R:POWO", "R:Tropicos",
                    "R:APWeb", "R:WoRMS", "R:TOL", "R:AnimalBase", "R:COLTax", "R:IRMNG", "R:Mammals", "R:MycoBank", "R:ICTV", "R:GTDB",
                     # Add all other templates here, should get noi= when adding noi= to other templates
                     "R:Brassibase", "R:LPSN", "R:USDA Plants", "R:AlgaeBasetax", "R:AmphibiaWebsp", "R:BugGuide", "R:EPPO", "R:FNA",
                     "R:GRIN species", "R:Gymnosperms", "R:ION", "R:IONq", "R:IUCN", "R:APWeb", "R:AviBase", "R:Fishbase", "R:AnimalDiversityWeb"
                ]
            ]},
        ]
    )]
}



#wikifix['cleanup_journal'] = {
#    'mode': 'function',
#    "fixes": [(fix_templates,
#        [
#            { "title": "*","templates":[
#                {"template":{"name":"cite-journal", "context_regex": r"^(?!.*([|]\s*journal*=\s*)).*$"},"changes":[{"action":["rename_param","title","journal"],"summary":"renamed title= to journal="}]}
#            ]},
#        ]
#    )]
#}

wikifix['cleanup_cite_web'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*title\s*=\s*Archived copy\s*[|}]"},"changes":[ {"action":["remove", "title"],"summary":"removed title=Archived copy"} ]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*titel\s*=\s*Archived copy\s*[|}]"},"changes":[ {"action":["remove", "titel"],"summary":"removed titel=Archived copy"} ]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*titel\s*="},"changes":[ {"action":["rename_param", "titel", "title"],"summary":"renamed titel to title"} ]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*quote\s*="},"changes":[ {"action":["rename_param", "quote", "passage"],"summary":"renamed quote= to passage="} ]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*deadurl\s*="},"changes":[{"action":["remove","deadurl"],"summary":"removed unused deadurl="}]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*dead-url\s*="},"changes":[{"action":["remove","dead-url"],"summary":"removed unused dead-url="}]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*df\s*="},"changes":[{"action":["remove","df"],"summary":"removed unused df="}]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*access-date\s*="},"changes":[ {"action":["rename_param", "access-date", "accessdate"],"summary":"renamed access-date= to accessdate="} ]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*access date\s*="},"changes":[ {"action":["rename_param", "access date", "accessdate"],"summary":"renamed access-date= to accessdate="} ]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*date\s*=\s*\d\d\d\d[–\-–]?\s*[{|}]"},"changes":[ {"action":["rename_param", "date","year"],"summary":"renamed param 'date' to 'year'"} ]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*entry\s*="},"changes":[ {"action":["rename_param", "title", "work"],"summary":"renamed title= to work="} ]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*chapter=Greenlandic-English Dictionary"},"changes":[ 
                {"action":["rename_param", "chapter", "work"],"summary":"renamed chapter= to work="},
                {"action":["rename_param", "title", "url"],"summary":"renamed title= to url="},
                ]}]},
            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*site\s*="},"changes":[ {"action":["remove", "website"],"summary":"removed website="} ]}]},
#            {"title":"*","templates":[{"template":{"name":"cite-web", "regex": r"[|]\s*work\s*="},"changes":[ {"action":["remove", "site"],"summary":"site= and work= are aliases, removed site="} ]}]},
        ]
    )]
}

wikifix['remove_taxlink_noshow'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {"title":"*","templates":[{"template":{"name":"taxlink", "regex": r"[|]\s*noshow\s*=\s*1"},"changes":[{"action":["remove","noshow"],"summary":"removed unused noshow=1"}]}]},
        ]
    )]
}

wikifix['remove_hu-verbpref_sep'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {"title":"*","templates":[{"template":{"name":"hu-verbpref", "regex": r"[|]\s*sep\s*="},"changes":[{"action":["remove","sep"],"summary":"removed unused sep="}]}]},
        ]
    )]
}

wikifix['remove_iew_volume'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {"title":"*","templates":[{"template":{"name":"R:ine:IEW", "regex": r"[|]\s*page(s)?\s*="},"changes":[{"action":["remove","volume"],"summary":"removed unused volume= (generated from page= value)"}]}]},
        ]
    )]
}


#eru1
#    {"title":"-nya","templates":[{"template":{"wikitext":"{{l|ms|-ڽ|sc=Arab}}","name":"l","parameters":[["1","ms"],["2","-ڽ"],["sc","Arab"]]},"changes":[{"action":["remove","sc"],"summary":"use automatically detected script code (Arab -> ms-Arab)"}]}]},
#    {"title":"-teen","templates":[{"template":{"wikitext":"{{t|ms|بلس|alt=... بلس|sc=Arab}}","name":"t","parameters":[["1","ms"],["2","بلس"],["alt","... بلس"],["sc","Arab"]]},"changes":[{"action":["remove","sc"],"summary":"use automatically detected script code (Arab -> ms-Arab)"}]}]},

# eru2
#{"summary":"fix Pashto (ps) transliteration: replace Cyrillic [[ә]] with Latin [[ə]]","title":"agriculture","templates":[{"bad_characters":["ә"],"template":{"name":"t+","parameters":[["1","ps"],["2","زراعت"],["3","m"],["tr","zәrā'at"]]},"link":{"term":["2","زراعت"],"lang":["1","ps"],"tr":["tr","zәrā'at"]},"changes":[{"action":["add","tr","zərā'at"]}],"fixed_tr":"zərā'at"}]},
#{"summary":"fix Japanese (ja) transliteration: replace Cyrillic [[о]] with Latin [[o]]","title":"ambient","templates":[{"bad_characters":["о"],"template":{"name":"t+","parameters":[["1","ja"],["2","環境"],["tr","かんきょう, kankyо̄"]]},"link":{"term":["2","環境"],"lang":["1","ja"],"tr":["tr","かんきょう, kankyо̄"]},"changes":[{"action":["add","tr","かんきょう, kankyō"]}],"fixed_tr":"かんきょう, kankyō"}]},


wikifix['w'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {
                "title":"*",
                "templates":
                    [ {"template":{
                        "name":"mul-symbol",
                            "regex": r"*"},
                       "changes":[
                            #{"action":["rename_param","page","2"],"summary":"rename page= to 2="},
                            {"action":["remove","script"],"summary":"removed unused script="},
                            #{"action":["remove","quotes"],"summary":"removed unused quotes="},
                            ]}
                     ]
            },
        ]
    )]
}


wikifix['cleanup_k'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {"title":"*","templates":[{"template":{"name":"katharevousa", "regex": "*"},"changes":[{"action":["remove","nocat"],"summary":"removed unused nocat="}]}]},
        ]
    )]
}



wikifix['taxlink2_to_taxlink'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {
                "title": "*",
                "templates":
                    [  {"template":{
                        "name": "taxlink2",
                        },
                        "changes":[
                          {"action":["rename_template","taxlink"],"summary":"deprecated, switching to {{taxlink}}"},
                        ]}
                    ]
            },
        ]
    )]
}

wikifix['mk'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {
                "title": "*",
                "templates":
                    [
                        {"template":{
                        "name": "mk-decl-noun-m",
                        "regex": "mk-decl-noun-m[|][^|]+$"
                        },
                        "changes":[
                          {"action":["remove","1"],"summary":"removed unused 1="},
                        ]},
                        {"template":{
                        "name": "mk-decl-noun-m",
                        "regex": r"mk-decl-noun-m[|].*[|]"
                        },
                        "changes":[
                          {"action":["set","1", ""],"summary":"removed unused 1="},
                        ]}
                    ]
            },
        ]
    )]
}

wikifix['instead'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {"title":"*","templates":[{"template":{"name_regex":"^R:.*", "regex": r"instead\s*=*1"},"changes":[
                {"action":["remove", "instead"]},
                {"action":["rename_template_regex", "R:(.*)", r"RQ:\1"],"summary":"use RQ: template instead of instead=1"},
            ]}]},
            {"title":"*","templates":[{"template":{"name_regex":"^RQ:.*", "regex": r"instead\s*=*1"},"changes":[
                {"action":["remove", "instead"]},
                {"action":["rename_template_regex", "RQ:(.*)", r"R:\1"],"summary":f"use RQ: template instead of instead=1"},
            ]}]}
        ]
    )]
}



wikifix['bg'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {"title":"*","templates":[{"template":{"name":"R:bg:BER", "regex": r"pages\s*="},"changes":[
                {"action":["rename_param","pages", "page"],"summary":"renamed pages= to page="},
            ]}]},
        ]
    )]
}


wikifix['eo-form'] = {
    'mode': 'function',
    "fixes": [(fix_templates,
        [
            {"title":"*","templates":[{"template":{"name":"eo-form of", "regex": r"[|]\s*nocap\s*=\s*1"},"changes":[{"action":["remove","nocap"],"summary":"removed unused nocap=1"}]}]},
        ]
    )]
}



import json

def prep_fixes(all_fixes, allow_wildcard=True):

    fixes = {}

    for item in all_fixes:
        assert not item.keys() - {"title", "section", "templates"}
        title = item.get("title", "*")
        assert allow_wildcard or title != "*"
        section = item.get("section", "*")
        where = (title, section)

        matches = defaultdict(list)
        for t in item["templates"]:
            assert t.keys() == {"template", "changes"}
            matches[t["template"]["name"]].append(t)

        fixes[where] = matches

    return fixes

def prep_fixes2(all_fixes, allow_wildcard=True):

    fixes = {}

    for item in all_fixes:
        assert item.keys() == {"title", "templates", "summary"}
        assert item["title"] not in fixes
        assert allow_wildcard or item["title"] != "*"

        summary = item["summary"]

        matches = defaultdict(list)
        for t in item["templates"]:
            assert t.keys() == {'bad_characters', 'template', 'link', 'changes', 'fixed_tr'}
            matches[t["template"]["name"]].append(t)

            for change in t["changes"]:
                change["summary"] = summary

        fixes[item["title"]] = matches

    return fixes



def fix_erutuon(text, title, summary, options):
    fixfile = "eru2.json"
    pagefile = "eru2.pages"

    with open(fixfile) as infile:
        fixes = prep_fixes2(json.load(infile), allow_wildcard=False)

    if not os.path.isfile(pagefile):
        with open(pagefile, "w") as outfile:
            for k in fixes:
                print(k, file=outfile)
        exit(1)

    if not title in fixes:
        return text

    return fix_templates(text, title, summary, fixes)

wikifix['erutuon'] = {
    'mode': 'function',
    "fixes": [(fix_erutuon, None)],
}

wikifix['polish_etydate'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_polish_etydate, None)],
    "post-fixes": [(ele_cleanup, None)],
}


from autodooz.fix_r_template import remove_urlencode as _remove_urlencode
def cleanup_journal(text, title, summary, options):

    if "cite-journal" not in text:
        return text

    wiki = mwparser.parse(text)
    replacements = []
    for t in wiki.filter_templates(matches="cite-journal", recursive=True):
        old = str(t)
        if t.has("chapter") and t.has("title") and not t.has("journal"):
            p = t.get("title")
            p.name = str(p.name).replace("title", "journal")
        new = str(t)
        if not new or new == old:
            continue
        replacements.append((old, new))

    if not replacements:
        return text

    for old, new in replacements:
        text = text.replace(old, new)

    summary.append(f"cite-journal: renamed title= to journal=")
    return text

wikifix['cleanup_journal'] = {
    'mode': 'function',
    "fixes": [(cleanup_journal, None)]
}



def dual_r(text, title, summary, options):

#    old = re.escape("""\
#-->|{{#if:{{{instead|}}}|""") + r"(?:\{\{\{lang\|)?([a-z, -]+)(?:\}\}\})?" + re.escape("""}}<!--
#-->|{{#if:{{{instead|}}}||lang}}={{#if:{{{instead|}}}||""") + r"(?:\{\{\{lang\|)?\1(:?\}\}\})?" + re.escape("}}")
#
#    old2 = re.escape("""\
#-->|{{#if:{{{instead|}}}|""") + r"(?:\{\{\{lang\|)?([a-z, -]+)(?:\}\}\})?" + re.escape("""}}<!--
#-->|lang={{#if:{{{instead|}}}||""") + r"(?:\{\{\{lang\|)?\1?(:?\}\}\})?" + re.escape("}}")
#
#    new = r"""{{{{#if:{{{instead|}}}|quote-book|cite-book}}<!--
#-->|{{{lang|\1}}}"""
#

    old = re.escape(
"""-->|{{#if:{{{instead|}}}|""") + r"[|]?(?:\{\{\{lang\|)?([a-z, -]*)(?:\}\}\})?" + re.escape("""}}<!--
-->|{{#if:{{{instead|}}}|""") + "[|]?" + re.escape("""lang}}={{#if:{{{instead|}}}|""") + "[|]?" + re.escape("""{{{lang|""") + r"\1?" + re.escape("""}}}""") + re.escape("""}}<!--""")

#-->|{{#if:{{{instead|}}}|                              lang}}={{#if:{{{instead|}}}|                             {{{lang|ar}}}}}<!--
#-->|{{#if:{{{instead|}}}||lang}}={{#if:{{{instead|}}}||""") + r"(?:\{\{\{lang\|)?\1?(?:\}\}\})?" + re.escape("""}}<!--""")

#-->|{{#if:{{{instead|}}}||{{{lang|ota}}}}}<!--
#-->|{{#if:{{{instead|}}}|lang}}={{#if:{{{instead|}}}|{{{lang|}}}}}<!--


#-->|{{#if:{{{instead|}}}||{{{lang|ota}}}}}<!--
#-->|{{#if:{{{instead|}}}||{{{lang|ar}}}}}<!--
#-->|{{#if:{{{instead|}}}|lang}}={{#if:{{{instead|}}}|{{{lang|}}}}}<!--
#-->|{{#if:{{{instead|}}}|lang}}={{#if:{{{instead|}}}|{{{lang|ar}}}}}<!--


#-->|{{#if:{{{instead|}}}||lang}}={{#if:{{{instead|}}}||]]<!--""") #"{{{lang|""") + r"[a-z]+" + re.escape("""}}}}}""")


#-->|{{#if:{{{instead|}}}|lang}}={{#if:{{{instead|}}}|{{{lang|ar}}}}}<!--


#-->|{{#if:{{{instead|}}}|{{{lang|ar}}}}}<!--
#-->|{{#if:{{{instead|}}}||lang}}={{#if:{{{instead|}}}||{{{lang|la}}}}}<!--

#-->|{{#if:{{{instead|}}}|en}}<!--
#-->|{{#if:{{{instead|}}}||lang}}={{#if:{{{instead|}}}||}}<!--



    new = r"""-->|{{{lang|\1}}}<!--"""


    new_text = re.sub(old, new, text)
#    new_text = re.sub(old2, new, new_text)
    if new_text != text:
        summary.append(f"use same params for cite and quote")

    return new_text

wikifix['dual_r'] = {
    'mode': 'function',
    "fixes": [(dual_r, None)]
}



from autodooz.fix_missing_headers import HeaderFixer
def fix_headers(text, title, summary, options):
    fixer = get_fixer(HeaderFixer)
    return fixer.process(text, title, summary, options)

wikifix['missing_headers'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(fix_headers, None)],
    "post-fixes": [(ele_cleanup, None)],
}


def esverbs(text, title, summary, options):

    if "{{d|" in text:
        return text

    if re.search(r"\b==[^=](?!panish)==", text):
        print("Remove spanish", title)
        return text

    def handled_line(line):
        line = line.strip()
        if line in ["", "==Spanish==", '===Pronunciation===', '{{es-pr}}', '===Verb===', '{{head|es|verb form}}',]:
            return True

        if line.startswith("# {{lb|es|obsolete}} {{es-compound of|") and line.count("{{") == 2:
            return True

        if line.startswith("# {{es-compound of|") and line.count("{{") == 1:
            return True

    lines = [l for l in text.splitlines() if not handled_line(l)]
    if lines:
        print("complex spanish", title)
        print(lines)
#        print(text)

    return text

    if title.endswith("óse"):
        return "{{d|bad form added by WF, correct form would be -ose not -óse}}\n" + text

    return text

    # -se verbs
    #pat=r'# \{\{es-compound of[|](?P<base>[^|}]*)[|]se[|](?P=base)[|](la|las|lo|los|le|les)[|]mood=(inf|infinitive)\}\}'
    #new=r'# {{es-verb form of|\g<base>}}'

    #pat=r'# \{\{lb\|es\|obsolete\}\} \{\{es-compound of[|](?P<base>[^|}]*)[|](?P<end>ar|er|ir)[|](?P=base)(?P=end)[|]se[|](la|las|lo|los|le|les)[|]mood=(pret)\}\}'
    pat=r'# \{\{lb\|es\|obsolete\}\} \{\{es-compound of[|](?P<base>[^|}]*)[|](?P<end>ar|er|ir)[|][^|}]*[|]se[|]mood=(pret)\}\}'
    new=r'# {{es-verb form of|\g<base>\g<end>|obsolete=1}}'
    new_text = re.sub(pat, new, text)

    if new_text != text:
        summary.append(f"/* Spanish */ convert to {{{{es-verb form of}}}}")

    return new_text


wikifix['esverbs'] = {
    'mode': 'function',
    "pre-fixes": [(ele_cleanup, None)],
    "fixes": [(esverbs, None)],
    "post-fixes": [(ele_cleanup, None)],
}



def oromo(text, title, summary, options):

    orig_text = text
    for line in [
            "* [https://play.google.com/store/apps/details?id=com.yayyoapps.buurana_engoro_dictionary Buurana Oromo–English Dictionary]",
            "* Eyob Abebe. 'Buurana Oromo–English Dictionary'. Android application."
            ]:
        text = text.replace(f"\n{line}", "")

    if orig_text == text:
        print(title, "no matches", orig_text)
        return text

    wikt = sectionparser.parse(text, title)
    if not wikt:
        return text

    to_remove = []
    for l2 in wikt.ifilter_sections(matches="Oromo", recursive=False):
        for section in l2.ifilter_sections():
            if section.title in ["References", "External links"] and section.content_wikilines == []:
                to_remove.append((section, section.parent))

        for section, parent in to_remove:
            parent._children.remove(section)

    new_text = str(wikt)

    new_wikt = sectionparser.parse(new_text, title)
    summary.append("/* Oromo */ removed link/reference to app")
    return str(new_wikt)



wikifix['oromo'] = {
    'mode': 'function',
    "fixes": [(oromo, None)],
}

