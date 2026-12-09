import enwiktionary_sectionparser as sectionparser
import re
import multiprocessing
import os
import sys
import mwparserfromhell as mwparser


from enwiktionary_sectionparser.posparser import ListItem
from autodooz.section_to_links import section_to_links

from autodooz.sections import ALL_POS, COUNTABLE_SECTIONS, ALL_LANGS
from .list_mismatched_headlines import is_header
EXTENDED_POS = ALL_POS.keys() | { "Abbreviations", "Han character", "Hanja", "Hanzi", "Kanji", "Symbol", "Cuneiform sign", "Sign values", "Suffix", "Definitions", "Idioms", "Predicative", "Relative" }


def multi(generator):
    count = 0
    for _ in generator:
        count += 1
        if count == 2:
            return True
    return False

class BylineFixer():

    SORTABLE = [k for k in sectionparser.PosParser.TYPE_TO_TEMPLATES.keys() if k not in ["sense"]]

    TYPE_TO_STYLE = { k: ":" for k in SORTABLE } | {
        "bare_ux": ":",
        "bare_uxi": ":",
        "quote": "*",
        "rfquote": ":",
        "bare_quote": "*",
        "sense": "#",
        "unknown": "#",
    }


    def __init__(self):
        self._summary = None
        self._log = []

    def fix(self, code, section, location="", details=None):
        # When running tests, section will be empty
        if not section:
            return

        if isinstance(section, sectionparser.SectionParser):
            page = section.page
            path = ""
            target = page
        else:
            page = section.page
            path = section.path

        if self._summary is not None:
            if path:
                self._summary.append(f"/*{path}*/ {location} {details}")
            else:
                self._summary.append(f"{location} {details}")

        self._log.append(("autofix_" + code, page, path, location, details))

    def condense_summary(self, summary):
        prev_prefix = None
        for idx, entry in enumerate(summary):
            prefix, _, message = entry.partition("*/ ")
            if not message:
                continue

            if prefix == prev_prefix:
                summary[idx] = message

            prev_prefix = prefix

    def warn(self, code, section, location="", details=None):
        self._log.append((code, section.page, section.path, location, details))


    def process(self, page_text, page, summary=None, options=None):
        # This function runs in two modes: fix and report
        #
        # When summary is None, this function runs in 'report' mode and
        # returns [(code, page, details)] for each fix or warning
        #
        # When run using wikifix, summary is not null and the function
        # runs in 'fix' mode.
        # summary will be appended with a description of any changes made
        # and the function will return the modified page text

        self._summary = summary
        self._log = []

        entry = None
        entry_changed = False

        # Skip this particular disaster
        if page.partition("#")[0] in ["уж", "だはんで", "-et", "-ttaa"]:
            return [] if summary is None else page_text

        entry = sectionparser.parse(page_text, page)
        if not entry:
            return [] if summary is None else page_text

        for section in entry.ifilter_sections():

            # not a pos section
            x = section
            if x.title not in EXTENDED_POS:

                if section.title in ["Related terms", "Derived terms", "Pronunciation", "Further reading", "References", "Usage notes", "See also"] and all((l.startswith("# ") and "{{lb" not in l) or l.strip() == "" for l in section.content_wikilines):
                    for i, l in enumerate(section.content_wikilines):
                        if l.startswith("#"):
                            section.content_wikilines[i] = "*" + l[1:]
                    self.fix("list_#_to_*", section, "", "converted # list to * list")
                    entry_changed = True
                    continue

                # skip Etymology sections with multiple items
                if section.title in ["Etymology", "Usage notes"] and multi(l for l in section.content_wikilines if l.startswith("# ")) and not any("{{lb" in l for l in section.content_wikilines):
                    continue

                for line in section.content_wikilines:
                    if line.startswith("# ") and section.title not in ["Collocations", "Synonyms", "Verb root", "Infinitive", "Holonyms", "Meronyms", "Coordinate terms", "Hypernyms", "Declension"]:
                        self.warn("sense_outside_pos", section, "", line)
                continue

            if not (x.parent and (x.parent.title in COUNTABLE_SECTIONS or x.parent.title in ALL_LANGS)):
                continue

            if x.title not in ALL_POS and x.title != "Idioms":
                continue

            # Navajo entries are a mess
            lang_name = section._topmost.title
            if lang_name == "Navajo":
                continue

            # Uses suffixusex as gloss
            if page == "-u" and section._topmost.title == "Icelandic":
                continue

            pos = sectionparser.parse_pos(section)
            if not pos:
                continue

            if any(re.search(r"(?<!{){\|", str(sense)) for sense in pos.senses):
                self.warn("sense_has_wikitable", section)
                continue

            old_pos_text = str(pos)

            for headline in pos.headlines:
                stripped = re.sub(r"\[\[\s*(image|file)\s*:.*?\]\]", "", headline, flags=re.IGNORECASE)
                if len(stripped) != len(headline) and "{{" in stripped:
                    wiki = mwparser.parse(headline)
                    replace = []
                    stripped = headline
                    for wikilink in wiki.ifilter_wikilinks(recursive=False):
                        stripped = stripped.replace(str(wikilink), "", 1)
                    for comment in wiki.ifilter_comments():
                        stripped = stripped.replace(str(comment), "", 1)
                    if "{{" in stripped:
                        self.warn("file_in_headline", section, "", headline)

            if not pos.senses:
                headline_idx = []
                sense_idx = []
                unhandled_idx = []

                for idx, line in enumerate(pos.headlines):
                    if not line:
                        continue
                    if is_header(line, lang_name):
                        headline_idx.append(idx)
                    elif line and line[0] in "#*:":
                        sense_idx.append(idx)
                    else:
                        unhandled_idx.append(idx)

                #print("NO SENSES", sense_idx, headline_idx)
                if not sense_idx and len(headline_idx) == 1 and headline_idx[-1] == len(pos.headlines)-1:
                    assert len(section.content_wikilines) == len(pos.headlines)

                    #self.warn("empty_sense_list", section)

                    # Special handling for templates that generate headlines and senses
                    if ("ru-" in pos.headlines[-1] and "-alt" in pos.headlines[-1]) or \
                       ("ar-" in pos.headlines[-1] and ("-inf-" in pos.headlines[-1] or "-coll-" in pos.headlines[-1])) or \
                       any(x in pos.headlines[-1] for x in ["ar-root", "ja-see", "zh-see", "ar-verb form", "ar-verb-form", "fa-num-symbol", "eu-verb form", "rif-verb form", "mt-verb form"]):
                            continue

                    # disable rfdef handling - not fun to maintain the allowlist
                    # lang_id = ALL_LANGS.get(section._topmost.title)
                    # section.content_wikilines.append("")
                    # section.content_wikilines.append("# {{rfdef|" + lang_id + "}}")
                    # pos = sectionparser.parse_pos(section)
                    # self.fix("missing_rfdef", section, "", "added rfdef to empty POS")

#                elif not sense_idx and len(headline_idx) and len(unhandled_idx):
#                        # Headline followed by lines that are missing #
#                        self.warn("no_senses", section)
#                        continue

                        # Special headling for headlines followed by lines that are missing # (needs manual verification)
#                        print("FIXING SENSES", headline_idx, len(pos.headlines), pos.headlines)
#                        for idx, line in enumerate(section.content_wikilines[headline_idx[-1]+1:], headline_idx[-1]+1):
#                            print(idx, line)
#                            if line:
#                                section.content_wikilines[idx] = "# " + line
#                        pos = sectionparser.parse_pos(section)
#                        self.fix("missing_prefix", section, "", "added missing prefix (manually reviewed)")

                else:

                    if not sense_idx:
                        if ("Korean:" in section.path and ":Syllable" in section.path):
                            pass
                        elif (":Classifier" in section.path):
                            pass
                        else:
                            self.warn("no_senses", section, "", str(pos))

                    elif not(headline_idx):
                        self.warn("missing_headline", section)

                    # Warn on non-consecutive headlines
                    elif not unhandled_idx and headline_idx and any(headline_idx[x] != headline_idx[x]+1 for x in range(len(headline_idx)-1)):
                        continue
                        if section._children:
                            self.warn("multi_headlines", section)
                        else:
                            self.warn("multi_headlines_no_children", section)

                    # Warn on senses before the first headline
                    elif sense_idx[0] < headline_idx[0]:
                        if section._children:
                            self.warn("headline_after_senses", section)
                        else:
                            self.warn("headline_after_senses_no_children", section)

                    elif unhandled_idx and all(pos.headlines[x].startswith("<!--") and pos.headlines[x].endswith("-->") for x in unhandled_idx):
                        #print("___", section.page, section.path, [pos.headlines[x] for x in unhandled_idx])
                        #all(pos.headlines[x].startswith("<!--") and pos.headlines[x].endswith("-->") for x in unhandled_idx):
                        self.warn("comment_in_sense_list", section)

                    else:

                        text = "\n".join(pos.headlines[sense_idx[0]:])
                        if len(text) > 512 and unhandled_idx:
                            text = "\n".join(pos.headlines[x] for x in unhandled_idx)

                        if len(text) > 512:
                            text = text[:500] + "\n..."
                        self.warn("unparsable_sense_list", section, "", text)
                    continue

            if self.has_stray_formatting(pos.senses, section):
                continue

            if self.has_mixed_subsenses(pos.senses, section):
                continue

            failed = self.fix_sense_list_levels(pos.senses, section)
            if failed:
                continue

            failed = self.fix_sense_list_prefix(pos.senses, section)
            if failed:
                continue

            # Run again to fix promoted children
            failed = self.fix_sense_list_prefix(pos.senses, section)
            if failed:
                continue

            failed = self.fix_sense_list_order(pos.senses, section)
            if failed:
                continue

            if section._topmost.title in ["Spanish", "Portuguese"]:
                failed = self.merge_nym_sections(pos.senses, section)
                if failed:
                    continue

            new_pos_text = str(pos)
            if old_pos_text != new_pos_text or pos.changelog:
                if pos.changelog:
                    self.fix("posparser", section, "", pos.changelog)

                section.content_wikilines = [new_pos_text]
                entry_changed = True

        if summary is None:
            return self._log

        self.condense_summary(summary)

        if entry_changed:
            return str(entry)

        return page_text




    def get_insert_index(self, line_type, sense):

        line_order = self.SORTABLE.index(line_type)
        for idx, byline in enumerate(sense._children):
            if byline._type not in self.SORTABLE or self.SORTABLE.index(byline._type) > line_order:
                return idx

        return len(sense._children)



    def merge_nym_sections(self, sense_list, section):
        """ Returns None on success, non-zero on error """

        changes = []

        # this must be sorted in the order of preference of the bylines
        NYM_SECTIONS = {
            "syn": "Synonyms",
            #"ant": "Antonyms"
        }

        for nym_type, section_title in NYM_SECTIONS.items():
            nym_sections = [s for s in section.filter_sections() if s.title == section_title]
            if not nym_sections:
                continue

            if len(nym_sections) > 1:
                self.warn(f"multi_{nym_type}", section, "", "")
                return -1


            if any(c._type in ["sense", "unknown", "bad"] for sense in sense_list for c in sense._children):
                self.warn("unmergable_unparsable_sense_list", section, "", "")
                return -1


            idx = 1
            nym_section = nym_sections[0]
            log = []
            links = section_to_links(nym_section, log)
            if not links:
                for error, page, error_section, details in log:
                    self.warn(f"sectionlist_{nym_type}_{error}", nym_section, "", details)
                return -1

            complex_links = [f"{title}:{link}" for title, titled_links in links.items() for link in titled_links if "{" in link or "[" in link]
            if complex_links:
                self.warn(f"unmergable_{nym_type}_complex_link", section, "", "; ".join(complex_links))


            def find_matching_senses(link_sense, sense_list):
                matches = []
                pattern = r"\b" + re.escape(link_sense) + r"\b"
                for i, sense in enumerate(sense_list):
                    if re.search(pattern, sense.data):
                        matches.append(i)

                return matches

            def match_links_to_senses(all_links, sense_list):

                assert all_links
                assert sense_list

                if len(all_links.keys()) > len(sense_list):
                    self.warn(f"unmergable_{nym_type}_more_values_than_targets", section, "", "")
                    return

                if all_links.keys() == {None}:
                    if len(sense_list) > 1:
                        self.warn(f"untitled_list_with_multiple_senses", section, "", "")
                        return
                    return { 0: None }

                if any(k is None for k in all_links.keys()):
                    raise ValueError(f"KEYMISMATCH", links)
                    return


                matches = {}

                for link_sense, links in all_links.items():
                    matched_senses = find_matching_senses(link_sense, sense_list)
                    if not matched_senses:
                        if len(all_links.keys()) == len(sense_list) == 1:
                            self.warn(f"single_title_does_not_match_single_sense", section, "", link_sense)
                        else:
                            self.warn(f"title_does_not_match_sense", section, "", link_sense)
                        return

                    if len(matched_senses) > 1:
                        self.warn(f"title_matches_multiple_senses", section, "", link_sense)
                        return

                    sense = matched_senses[0]
                    if sense in matches:
                        self.warn(f"sense_matched_by_multiple_titles", section, "", link_sense)
                        return

                    matches[sense] = link_sense

                return matches


            lang, page = list(section.lineage)[-2:]


            matches = match_links_to_senses(links, sense_list)
            if not matches:
                return

            merge_type = f"merge_{nym_type}" if links.keys() == {None} else f"merge_{nym_type}_by_sense"

            lang_id = ALL_LANGS[lang]
            for sense_num, link_sense in matches.items():

                nym_links = links[link_sense]
                sense = sense_list[sense_num]

                #  make sure there's not an existing nym line
                if any(c._type == nym_type for c in sense._children):
                    self.warn(f"sense_has_existing_{nym_type}", section, "", str(sense))
                    return

                if sum(len(l) for l in nym_links) > 150:
                    self.warn(f"long_{nym_type}", nym_section, "", str("|".join(nym_links)))
                    return

                byline_idx = self.get_insert_index(nym_type, sense)
                nymline = ListItem(sense, sense.prefix + ":", "{{" + nym_type + "|" + lang_id + "|" + "|".join(nym_links) + "}}" , nym_type)

                changes.append((nym_type, merge_type, nym_section, byline_idx, sense, nymline))

        if not changes:
            return

        if any( section.filter_sections(matches=lambda x: x.title in [ "Hypernyms", "Hyponyms", "Meronyms", "Holonyms", "Troponyms" ] )):
            self.warn("has_other_nyms", changes[0][2])
            return

        removed = []
        # since changes are buffered and inserted by index, when running with more than just "syn",
        # take care to iterate in the reverse order of insertion to avoid conflicts
        for insertion_order in reversed(NYM_SECTIONS.keys()):
            for nym_type, merge_type, nym_section, byline_idx, sense, nymline in changes:
                if nym_type != insertion_order:
                    continue

                sense._children.insert(byline_idx, nymline)
                if nym_section not in removed:
                    nym_section.parent._children.remove(nym_section)
                    removed.append(nym_section)
                self.fix(merge_type, nym_section, "", f"merged into sense bylines")



    def has_mixed_subsenses(self, sense_list, section):
        """ Returns true if mixed subsenses (## plus #: or #*) found, otherwise False """
        for idx, sense in enumerate(sense_list, 1):
            if any(c.prefix.endswith("#") for c in sense._children) and not all(c.prefix.endswith("#") for c in sense._children):
                self.warn("mixed_subsenses_and_peers", section, f"sense{idx}")
                return True

            if self.has_mixed_subsenses(sense._children, section):
                return True


    def has_stray_formatting(self, sense_list, section):
        """ Returns true if stray formatting found, otherwise False """

        for idx, sense in enumerate(sense_list, 1):
            if sense.data and sense.data[0] in ":*#":
                self.warn("duplicate_formatting", section, f"sense{idx}", f"{sense.prefix} {sense.data}")
                return True

#            if hasattr(sense, "_children"):
            if self.has_stray_formatting(sense._children, section):
                return True


    def fix_sense_list_order(self, sense_list, section):
        """ Returns None on success, non-zero on error """

        is_valid = self.validate_sense_list(sense_list, section)

        if is_valid:
            for idx, sense in enumerate(sense_list, 1):
                if sense._children:
                    orig_children = list(sense._children)
                    sense._children.sort(key=lambda x: self.SORTABLE.index(x._type))

                    if orig_children != sense._children:
                        self.fix("byline_order", section, f"sense{idx}", "sorted bylines")

    def fix_sense_list_prefix(self, sense_list, section):
        """ Returns None on success, non-zero on error """

        if not sense_list:
            #self.warn("empty_sense_list", section, "", "")
            return

        style = sense_list[0].style
        if not all(s.style == style for s in sense_list):

#            if len(sense_list) > 1 and sense_list[-1]._type not in ["unknown", "sense"]:
#                parent = sense_list[0]
#                child = sense_list.pop()
#                child.parent = parent
#                child.level = parent.level +1
#                child.prefix = parent.prefix + ":"
#                child.style = self.TYPE_TO_STYLE[child._type]
#
#                parent._children.append(child)
#                self.fix("stray_" + child._type, section, parent.name, "adopted stray " + child._type)
#            else:
                text = "\n".join(map(str,sense_list))
                if len(text) > 512:
                    text = text[:500] + "\n..."
                self.warn("mixed_sense_styles", section, "", text)
                return True

        for idx, sense in enumerate(sense_list, 1):
            if sense._type not in ["unknown", "sense"]:
                self.warn("unhandled_sense_item", section, f"sense{idx}", f"({sense._type}) {sense.prefix} {sense.data}")
                return True

            if sense.prefix != "#":

                if sense._type == "sense":
                    sense.level = 1
                    sense.style = "#"
                    sense.prefix = "#"
                    self.fix("sense_prefix", section, f"sense{idx}", "fixed sense prefix")
                else:
                    # THIS REQUIERES MANUAL VERIFICATION
                    #sense.level = 1
                    #sense.style = "#"
                    #sense.prefix = "#"
                    #self.fix("sense_prefix", section, f"sense{idx}", "fixed sense prefix  (manually verified)")

                    self.warn("unexpected_l1_item", section, f"sense{idx}", f"{sense.prefix} {sense.data}")
                    return True


            # TODO: If all children are ["unknown", "sense"], treat them as subsenses and parse grandchildren as bylines
            # TODO: Only cleanup children for senses that should have children
            for child in sense._children:
                self.cleanup_sense_item(child, section)


    ALL_LABELED_BYLINES = ["syn", "ant", "hyper", "hypo", "holo", "mero", "tropo", "comero", "cot", "parasyn", "perfect", "imperfect", "active", "midvoice", "alti", "co", "cot" ]
    TYPE_DISALLOWED_CHILDREN = {
            k: ["syn", "ant", "hyper", "hypo", "holo", "merq", "tropo", "comero", "cot", "parasyn", "perfect", "imperfect", "active", "midvoice", "alti", "co", "cot", "quote", "ux" ]
            for k in ALL_LABELED_BYLINES }
    TYPE_DISALLOWED_CHILDREN |= {
        "quote": ALL_LABELED_BYLINES,
        "ux": ALL_LABELED_BYLINES + ["quote", "ux"],
    }

    def promote_bad_children(self, item_list, item_idx, section):

        item = item_list[item_idx]
        disallowed_children = self.TYPE_DISALLOWED_CHILDREN.get(item._type)

        bad_children = []
        for idx, child in enumerate(item._children):
            if disallowed_children and child._type in disallowed_children:
                bad_children.append(idx)

        for bad_child_idx in reversed(bad_children):
            new_sibling = item._children.pop(bad_child_idx)

            new_sibling.parent = item.parent
            new_sibling.level = item.level
            new_sibling.prefix = item.prefix[:-1] + new_sibling.style

            item_list.insert(item_idx+1, new_sibling)

            self.fix("bad_child", section, new_sibling.name, "promoted 1 level")

        idx = 0
        while idx < len(item._children):
            self.promote_bad_children(item._children, idx, section)
            idx += 1


    def fix_sense_list_levels(self, sense_list, section):
        """ Returns None on success, non-zero on error """

        # First, promote any bad child items
        idx = 0
        while idx < len(sense_list):
            self.promote_bad_children(sense_list, idx, section)
            idx += 1

    def cleanup_sense_item(self, item, section, update_style=True):

        old_prefix = item.prefix

        # Warn if encountering an "unknown" byline in most circumstances
        if item._type in ["unknown", "sense"]:


            # Don't warn about children of unhandled lines
            if item.parent and item.parent._type == "unknown":
                pass

            # Don't warn on subsenses of senses
            elif item._type == "sense" and (not item.parent or item.parent._type == "sense"):
                pass

            # Don't warn on sublines of bare_quotes and bare_ux, they're probably passages or translations
            elif item.parent and item.parent._type in ["bare_quote", "bare_ux"]:
                pass

            # old RQ: templates that can't handle passage= may have child lines
            elif item.parent and item.parent._type == "quote" and "RQ:" in item.parent.data and "passage=" not in item.parent.data:
                pass
#            # Don't warn about deeply nested bylines
#            elif item.level > 2:
#                pass

            else:
#                if item.data.startswith("{{") and item.data.endswith("}}"):
#                    m = re.match(r"{{\s*(.*?)[|}]", item.data)
#                    if m:
#                        template = m.group(1).strip()
#                        self.warn("unhandled_byline_template", section, f":::{template}")
#                    else:
#                        self.warn("unhandled_byline", section, item.name, f"{item.prefix} {item.data}")
#                else:
                    self.warn("unhandled_byline", section, item.name, f"{item.prefix} {item.data}")


        elif update_style:
            expected_style = self.TYPE_TO_STYLE.get(item._type)
            if expected_style and item.style != expected_style:
                self.fix("byline_style", section, item.name, f"fixed {item._type} style")
                item.style = expected_style
                item.prefix = item.parent.prefix + item.style

        if item.level != item.parent.level + 1:
            self.fix("byline_depth", section, item.name, "fixed list item depth")
            item.level = item.parent.level + 1
            item.prefix = item.parent.prefix + item.style

        if item.prefix != item.parent.prefix + item.style:
            self.fix("byline_prefix", section, item.name, "fixed list item prefix")
            item.prefix = item.parent.prefix + item.style

        for child in item._children:
            # Only fix the style tags of for senses and sub-senses
            # This allows #* bare quote to be followed by #*: {{quote}}
            parent_is_sense = item._type == "sense" and item.style == "#"
            self.cleanup_sense_item(child, section, update_style=parent_is_sense)


    def fix_complex_byline(self, byline, section=None):

        m = re.search(sectionparser.PosParser.re_templates, byline.data)
        if not m:
            return

        template_type = sectionparser.PosParser.template_to_type[m.group('t')]

        if template_type in sectionparser.PosParser.ALL_NYMS:
            return self.fix_nym_byline(template_type, byline, section)
        else:

# manual cleanup
#            if template_type == "ux":
#                text = byline.data
#                text = text.rstrip(".")
#
#                if text != byline.data:
#                    byline._type = "ux"
#                    byline.data = text
#                    self.fix(f"{template_type}_cleanup", section, byline.name, f"removed . after ux template")
#                    return True

#                return self.fix_nym_byline(template_type, byline, section)
            if section:
                self.warn(f"complex_{template_type}", section, "sense" + byline.name[1:], str(byline))
            return

    def fix_nym_byline(self, template_type, byline, section):

        prev = None
        extra = byline.data
        while prev != extra:
            prev = extra
            extra = re.sub(r"\s*(<!--.*?-->|{{[^{}]*}})", "", prev)

        replacements = []
        extra_qualifiers = []
        extra_nyms = []

        full_extra = extra
#        extra = extra.replace("'&nbsp;", " ")
#        extra = extra.replace("'&ndash;", "-")
        extra = extra.strip("\",;. ")
        if extra:

            m = re.match(r"^('')?\(('')?(?P<q>[^()]*?)('')?\)('')?$", extra, flags=re.DOTALL)
            if m:
                extra_qualifiers.append(m.group('q'))
                replacements.append((full_extra, ""))

            else:
                # Not safe to run automatically
                # convert trailing "[[nym2]], [[nym3]]" to extra nyms
                #PAT = r"(\s*\[\[(?P<extra>.*?)\]\][,;]?\s*)"
                #if re.match(f"^{PAT}+$", extra):
                #    extra_nyms += [m.group('extra') for m in re.finditer(PAT, extra)]
                #    print("MATCHES", extra_nyms)
                #    replacements.append((full_extra, ""))

                #else:
                    self.warn(f"complex_{template_type}_unhandled_text", section, "sense" + byline.name[1:], str(byline))
                    return

        wiki = mwparser.parse(byline.data)
        templates = wiki.filter_templates(recursive=False)
        if not templates:
            if section:
                self.warn(f"complex_{template_type}_no_templates", section, "sense" + byline.name[1:], str(byline))
            return

        template = templates.pop(0)
        while template.name.strip() in ["anchor", "sense"]:
            template = templates.pop(0)

        # Only add qualifiers to single syn templates
        if extra_qualifiers and templates:
            if section:
                self.warn(f"complex_{template_type}_bare_quote_and_other_templates", section, "sense" + byline.name[1:], str(byline))
            return

        if templates:
            # Handle extra qualifier templates
            if len(templates) == 1 and templates[0].name.strip() in ["attn"]:
                pass

            elif len(templates) == 1 and templates[0].name.strip() in ["i", "q", "qual", "qualifier", "gloss", "lb"]:

                q_template = templates[0]

                first_param = 2 if q_template.name.strip() in ["lb"] else 1

                if not q_template.has(first_param):
                    print("no 1= param in qualifier", section.page, byline.data)
                    return

                if extra_qualifiers:
                    if section:
                        self.warn(f"complex_{template_type}_dup_qualifiers", section, "sense" + byline.name[1:], str(byline))
                    return

                if len(q_template.params) > first_param:
                    print("multiple qualifiers", section.page, byline.data)
                    qualifier = "; ".join(str(x.value) for x in q_template.params[first_param-1:])
                else:
                    qualifier = q_template.get(first_param)
                    if qualifier.startswith("''") and qualifier.endswith("''"):
                        qualifier = qualifier.strip("'")

                extra_qualifiers.append(qualifier)
                replacements.append((str(q_template), ""))
                #replacements.append((full_extra, ""))

            else:
                lang_id = template.get(1).strip()
                mergeable_templates = sectionparser.PosParser.TYPE_TO_TEMPLATES[template_type] + ["l", "l-line"]
                unhandled = [t for t in templates if t.name.strip() not in mergeable_templates]
                if unhandled:
                    if section:
                        self.warn(f"complex_{template_type}_unhandled_template", section, "sense" + byline.name[1:], str(byline))
                    return

                lang_mismatch = [t for t in templates if t.get(1).strip() != lang_id and t.name.strip() not in ["sense", "anchor"]]
                if lang_mismatch:
                    if section:
                        self.warn(f"{template_type}_lang_mismatch", section, "sense" + byline.name[1:], str(byline))
                    return

                for t in templates:
                    if len(t.params) != 2:
                        return
                    extra_nyms.append(t.get(2).strip())
                    replacements.append((str(t), ""))
                #replacements.append((full_extra, ""))


#        if template_type == "ux" and len(extra_qualifiers) == 1:
#            old = str(template) # + extra_data
#            template.add("q", extra_qualifiers[0])
#            new = str(template)
#            replacements.append((old, new))
#            if section:
#                self.fix(f"{template_type}_bare_qualifier", section, byline.name, f"merged bare {template_type} qualifier into template")


        if extra_qualifiers:
            if len(template.params) != 2 or not template.has(2):
                if section:
                    self.warn(f"complex_{template_type}_multi_values_with_qualifier", section, "sense" + byline.name[1:], str(byline))
                return

            old = str(template)
            if "<q" in template.get(2):
                if section:
                    self.warn(f"complex_{template_type}_multi_qualifiers", section, "sense" + byline.name[1:], str(byline))
                return

            for qualifier in extra_qualifiers:
                template.add(2, template.get(2).rstrip() + f"<qq:{qualifier}>")

            new = str(template)
            replacements.append((old, new))
            if section:
                self.fix(f"{template_type}_bare_qualifier", section, byline.name, f"merged bare {template_type} qualifier into template")

        if extra_nyms:
            max_param = max(int(p.name.strip()) for p in template.params if p.name.strip().isdigit())
            old = str(template)
            for idx, extra_nym in enumerate(extra_nyms, 1):
                template.add(max_param+idx, extra_nym)

            new = str(template)
            replacements.append((old, new))
            if section:
                self.fix(f"{template_type}_bare_extra", section, byline.name, f"merged bare {template_type} items into template")

        text = byline.data
        for old, new in replacements:
            new_text = text.replace(old, new)
            if new_text == text:
                return
                raise ValueError("ERROR replacing text", text, replacements)
            text = new_text

        text = text.rstrip(",; ")

        byline._type = template_type
        byline.data = text

        return True



    def validate_sense_list(self, sense_list, section):

        for idx, sense in enumerate(sense_list, 1):
            if sense.prefix != "#":
                self.warn("invalid_l1_sense_prefix", section, f"sense{idx}", sense.prefix)
                return False

            if sense._type not in ["unknown", "sense"]:
                self.warn("l1_sense_item_not_sense", section, f"sense{idx}", sense.prefix)
                return False

            if sense.level != 1:
                self.warn("top_sense_level_not_l1", section, f"sense{idx}", sense.level)
                return False

            seen = set()
            # only handle one level of children
            for child in sense._children:

                if child._type in [ "bare_ux", "bare_quote" ]:
                    # No need to warn, handled by fix_bare_ux and fix_bare_quotes
                    return False

                # Detect items with templates that would classify them by type, but labelled unknown
                # indicates that the line is not a single template wrapper
                if child._type == "unknown":
                    fixed = self.fix_complex_byline(child, section)
                    if not fixed:
                        return False

                # don't warn on subsenses
                if child._type in ["sense", "unknown"]:
                    # TODO: Don't warn here until senses with nested senses are handled
                    self.warn("unhandled_byline_type", section, f"sense{idx}", f"{child.prefix} {child.data}")
                    return False

                # non-sortable items shouldn't be children of senses
                if child._type not in self.SORTABLE:
                    self.warn("unhandled_byline_type", section, f"sense{idx}", f"{child.prefix} {child.data}")
                    return False

                if child.level != sense.level + 1:
                    self.warn("bad_byline_depth", section, "sense" + child.name[1:])
                    is_valid = False

                if self.TYPE_TO_STYLE[child._type] != child.style:
                    self.warn("bad_byline_style", section, "sense" + child.name[1:])
                    is_valid = False

                if child._children and child._type not in ["quote", "ux"]:
                    self.warn("byline_has_children", section, "sense" + child.name[1:], str(child))
                    return False

                if child._type in seen and child._type not in ["quote", "ux", "co", "rfquote"]:
                    self.warn("duplicate_byline_type", section, f"sense{idx} has multiple {child._type}", str(sense))
                    return False

                seen.add(child._type)

        return True
