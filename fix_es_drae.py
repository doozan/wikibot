import enwiktionary_sectionparser as sectionparser
import re
import sys

from collections import defaultdict

def clean(t):
    if not t:
        return ""
    new = t.replace("[", "").replace("]", "").replace("  ", " ")
    return new


def must_use_target(link):
    if link.startswith("-") or link.startswith("‒́"):
        return True
    words = link.split()
    if len(words) <= 1:
        return False
    if any(w.endswith(")") for w in words):
        return True
    # grep -A1 "^_____" ../drae_data/drae.2026.data | grep -Po "\[.*?\]" | sort | uniq -c | sort -r -n
    triggers = {"alguien", "a", "algo", "su", "una", "sus", "o", "persona", "un", "etc.", "le"}
    if triggers & set(words):
        return True


class DraeFixer():

    def __init__(self, link_filename, logger=None):
        self.logger = logger
        self.drae_links, self.must_link_by_id = self.load_links(link_filename)
        self.all_clean_targets = set(clean(t.lower()) for t in self.drae_links)

    def log(self, *args, **kwargs):
        if self.logger:
            self.logger.add(*args, **kwargs)

    @staticmethod
    def load_links(filename):
        drae_links = defaultdict(list)
        must_link_by_id = {}
        with open(filename) as infile:
            for line in infile:
                form, link = line.strip().split("\t")
                if link.startswith("#"):
                    link_id = link[1:]
                    link = form
                elif " " in form and "#" in link:
                    link_id = link
                    link = form
                else:
                    link_id = None

                # forms with question marks must use direct link id
                if "?" in link:
                    must_link_by_id[link] = link_id

                # link to the form and let REA's website redirect it to the lemma
                if (form != link) and link_id is None and not must_use_target(link):
                    drae_links[form].append(form)
                else:
                    drae_links[form].append(link)

        return drae_links, must_link_by_id

    def get_targets(self, text, title):
        links = sorted(set(self.drae_links.get(title, [])))

        # Handle cases where wiktionary uses -r for a lemma but DRAE uses -rse (and vice versa)
        # suicidar, autocensurarse
        if not links and ("{{es-verb}}" in str(text) or "{{es-verb|" in str(text)):
            if title.endswith("r"):
                links = sorted(set(self.drae_links.get(title + "(se)", [])))
            elif title.endswith("rse"):
                links = sorted(set(self.drae_links.get(title[:-2], [])))

        return links


    def fix_missing_drae(self, text, title, summary=None):

        if "{{R:DRAE" in text:
            text = text.replace("{{R:DRAE", "{{R:es:DRAE")

            if summary is not None:
                summary.append("/*Spanish*/ renamed R:DRAE to R:es:DRAE")

            return text


        # Do nothing if it already exists on the page
        if re.search(r"{{R:es:DRAE\s*[|}]", text):
            return text


        # Skip single letters
        if len(title) == 1:
            return text

        entry = sectionparser.parse(text, title)
        if not entry:
            return text

        spanish = next(entry.ifilter_sections(matches="Spanish", recursive=False), None)
        if not spanish:
            return text

        targets = self.get_targets(text, title)
        if not targets:
            # TODO: Log lemma without DRAE
            return text

        if len(targets) > 1:
            self.log("drae_link_missing", title, "('" + "', '".join(targets) +"')")

        target = targets[0]
        self.log("drae_link_missing_autofix", title, target)

        drae_line = "* " + self.make_drae_template(title, target)


        # Remove DRAE line if it appears in References or See also
        remove_section = []
        for section in spanish.ifilter_sections(matches=lambda x: x.title in ["Further reading", "See also", "References"]):
            section.content_wikilines = [l for l in section.content_wikilines if l != drae_line]
            # IF the section is now empty, remove it
            if not section.content_wikilines:
                remove_section.append(section)
        for section in remove_section:
            idx = section.parent._children.index(section)
            section.parent._children.pop(idx)

        section = next(spanish.ifilter_sections(matches="Further reading"), None)

        if section:
            if drae_line in str(section):
                return text
        else:
            section = sectionparser.Section(spanish, 3, "Further reading")

            # New section goes before the first Anagrams section, if it exists
            pos = [x for x,e in enumerate(spanish._children) if e.title == "Anagrams"]
            if pos:
                spanish._children.insert(pos[0], section)

            # Otherwise, at the end
            else:
                spanish._children.append(section)

        section.content_wikilines.insert(0, drae_line)

        if summary is not None:
            summary.append("/*Spanish*/ added missing DRAE link")

        return str(entry).rstrip()


    def is_valid_link(self, link):
        if link in self.all_clean_targets:
            return True

        cleaned =  clean(link).lower()
        if cleaned in self.all_clean_targets:
            return True

        # check for -rse forms of -r verbs
        check = re.sub(r"r(?=\s|$)", "rse", cleaned)
        if re.sub(r"r(?=\s|$)", "rse", cleaned) in self.all_clean_targets:
            return True

        # check for -r forms of -rse verbs
        if re.sub(r"rse(?=\s|$)", "r", cleaned) in self.all_clean_targets:
            return True

        return False

    def fix_wrong_drae(self, text, title, summary=None):
        fixes = []
        if "{{R:DRAE" in text:
            fixes.append(("$^", ""))
            text = text.replace("{{R:DRAE", "{{R:es:DRAE")

        entry = sectionparser.parse(text, title)
        if not entry:
            return text

        spanish = next(entry.ifilter_sections(matches="Spanish", recursive=False), None)
        if not spanish:
            return text
        section = next(spanish.ifilter_sections(matches="Further reading"), None)
        if not section:
            return text

        new_section = str(section)
        templates = list(re.finditer(r"{{R:es:DRAE\s*([|].*?|)}}", new_section))

        if not templates:
            return text

        # Validate existing links
        targets = self.get_targets(text, title)

        clean_targets = sorted(set(clean(target) for target in targets))

        used_targets = sorted(set(clean(self.get_template_target(template, title)) for template in templates))

        # all links match expected, valid links. nothing to do here
        if used_targets and all(t in clean_targets for t in used_targets):
            return text

        invalid_links = [t for t in used_targets if not self.is_valid_link(t)]

        if not clean_targets:
            if invalid_links:
                self.log("drae_link_unknown_target", title, "; ".join(invalid_links))
                return text

            # don't warn if it's just targeting a valid alt-case form of the page name
            elif len(used_targets) == 1 and (clean(title.lower()) == used_targets[0].lower()):
                pass

            # template uses a valid target, but the page title is not a valid target
            else:
                self.log("drae_link_custom_target", title, "; ".join(used_targets))
            return text

        if invalid_links and (len(clean_targets) != 1 or len(used_targets) != 1):
            self.log("drae_link_unknown_target", title, "; ".join(invalid_links))
            return text

        if len(clean_targets) < len(used_targets):
            self.log("drae_link_multi_target_count_mismatch", title, "; ".join(used_targets) + " != " + "; ".join(clean_targets))
            return text

        if len(clean_targets) > 1:
            self.log("drae_link_multi_target_mismatch", title, "; ".join(used_targets) + " != " + "; ".join(clean_targets))
            return text

        # replace the bad link with the good link
        assert len(clean_targets) == len(used_targets) == 1, [clean_targets, used_targets]
        self.log("drae_link_wrong_target_autofix", title, used_targets[0] + " -> " + targets[0])
        template_text = templates[0].group(0)
        fixes.append((template_text, self.make_drae_template(title, targets[0])))

        '''
        for template in templates:
            template_text = template.group(0)
            target = clean(self.get_template_target(template, title))
            if target in clean_targets:
                continue

                if target != title:
                    if " " in title and target and " " not in target:
                        if len(targets) > 1:
                            self.log("drae_link_custom_target", title, f"is '{target}', should be ('{', '.join(targets)}')")
                        else:
                            # If the existing link is to a single word, but the page is a phrase
                            # and there a matching phrase in drae, replace the link
                            self.log("drae_link_wrong_target_autofix", title, targets[0])
                            fixes.append((template_text, self.make_drae_template(title, targets[0])))
                    if " " in title and target and " " in target:
                        if len(targets) > 1:
                            self.log("drae_link_custom_target", title, f"is '{target}', should be ('{', '.join(targets)}')")
                        else:
                            # If the existing link is to a single word, but the page is a phrase
                            # and there a matching phrase in drae, replace the link
                            self.log("drae_link_wrong_target_autofix", title, targets[0])
                            fixes.append((template_text, self.make_drae_template(title, targets[0])))
                     else:
                        self.log("drae_link_custom_target", title, f"is '{target}', should be ('{', '.join(targets)}')")
                        #self.log("drae_link_custom_target", title, "('" + "', '".join(targets) +"')")
                else:
                    if len(targets) > 1:
                        self.log("drae_link_wrong_target", title, "('" + "', '".join(targets) +"')")
                    else:
                        self.log("drae_link_wrong_target_autofix", title, targets[0])
                        fixes.append((template_text, self.make_drae_template(title, targets[0])))
            else:
                if target in self.drae_links:
                    self.log("drae_link_custom_target", title, f"('{target}')")
                else:
                    self.log("drae_link_no_target", title, f"('{target}')")
        '''

        if not fixes:
            return text

        for old, new in fixes:
            section.content_wikilines = [i.replace(old, new) for i in section.content_wikilines]

        if summary is not None:
            summary.append("/*Spanish*/ adjusted DRAE link")

        return str(entry)

    @staticmethod
    def get_template_target(template, title):
        if not template.group(1).strip():
            return title

        params = template.group(1).split("|")
        for param in params[1:]:
            if "=" not in param:
                target = param.strip()
                break
            elif "entry=" in param:
                target = params[1].split("=")[1].strip()
                break
            else:
                print("XXXXXXX", title, "unhandled template", template.group(0), file=sys.stderr)
                target = "<!--AUTODOOZ unhandled-->"

        return target.strip()

    @staticmethod
    def make_drae_template(title, target):
        if target == title:
            target = ""
        elif "#" in target:
            page, _id = target.split("#")
            target = "|" + page + "|id=" + _id
        else:
            target = "|" + target

        return "{{R:es:DRAE" + target + "}}"
