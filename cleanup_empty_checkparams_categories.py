#!/usr/bin/python3

import pywikibot
import re
import sys
import subprocess
import time
from datetime import datetime, timedelta

site = pywikibot.Site() #"en", "wiktionary")
site.login()

def has_recent_edits(page):
    # Return true if the latest revision of a page is more than 1 week old
    current_time = datetime.utcnow()
    cutoff = timedelta(days=6)

    try:
        last_revision = page.latest_revision
        last_revision_time = last_revision['timestamp']
        return current_time - last_revision_time < cutoff
    except pywikibot.exceptions.NoPageError:
        return False
    except e:
        raise e


def handles_errors(page_text):
    return "#invoke:quote" in page_text or "#invoke:checkparams|error" in page_text


def update(template_name):

    page = pywikibot.Page(site, template_name)
    page_text = page.text

    if handles_errors(page_text):
        return True

    if has_recent_edits(page):
        print(template_name, "has been recently edited, skipping", " "*50)
        return False


    # convert to R/RQ templates to use module
    if template_name.startswith("Template:R:") or template_name.startswith("Template:RQ:"):

        fix = "r_template" if template_name.startswith("Template:R:") else "rq_template"
        subprocess.run(["./scripts/wikifix", "--fix", fix, f"-page:{template_name}", "--always"])

        if handles_errors(page_text):
            print(template_name, "converted", " "*50)
            return True


    new_text = page_text.replace("#invoke:checkparams|warn", "#invoke:checkparams|error")
    if new_text != page_text:
        page.text = new_text
        page.save("no existing calls with bad parameters, throw error instead of warning to avoid future misuse")

    if handles_errors(page.text):
        #print(template_name, "updated", " "*50)
        return True

    print(template_name, "needs manual update", " "*50)
    return False


def remove_category(category_name):

    page = pywikibot.Page(site, category_name)
    if page.text != "{{auto cat}}":
        print("UNHANDLED TEXT (should be {{auto cat}})", category_name, [page.text])
        return

    page.text = "{{d|empty category, no longer needed}}"
    page.save("empty category, no longer needed")



# ./scripts/wikisearch --full ../spanish_data/2026-07-01/templates.enwikt.txt.bz2 "checkparams\|warn" | awk '{ if (match($0, /^_____(Template:[^:]*):_____/, a)) print a[1] }' > checkparams.txt
#checkparam_templates = set()
#with open("checkparams.txt") as infile:
#    checkparam_templates = { l.strip() for l in infile }

search_query = r'insource:/\{\{\#invoke:checkparams\|warn[}|]/'
namespace = 10 # Templates:
results = site.search(search_query, namespaces=namespace)
checkparam_templates = set(page.title() for page in results)

scanned_templates = set()

def scan_categories():
    gp_cat = pywikibot.Category(site, 'Category:Pages using invalid parameters when calling templates')

    count = 0
    empty_count = 0
    total_warnings = 0

    p_total =  gp_cat.categoryinfo["subcats"]
    for p_idx, p_cat in enumerate(gp_cat.subcategories(), 1):
        all_children_empty = True
#        p_cat = pywikibot.Category(site, 'Category:Pages using bad params when calling Greek templates')
        c_total =  p_cat.categoryinfo["subcats"]
        for c_idx, c_cat in enumerate(p_cat.subcategories(), 1):
            #time.sleep(.1)
            count += 1

            has_subcats = any(c_cat.subcategories())
            if has_subcats:
                print("has_subcats:", c_cat.title(), file=sys.stderr)

            page_count = len(list(p for p in c_cat.articles() if "Talk:" not in p.title() and "User:" not in p.title()))
            if page_count > 50:
                print(page_count, c_cat.title().ljust(120), file=sys.stderr)
            total_warnings += page_count

            m = re.search("^Category:Pages using invalid parameters when calling (Template:.*)", c_cat.title())
            if not m:
                print("NO MATCH", c_cat.title(), file=sys.stderr)
                continue
            template_name = m.group(1)
            scanned_templates.add(template_name)

            print(f"{empty_count}/{count} {p_idx}/{p_total} {c_idx}/{c_total} {total_warnings} {p_cat} | {len(checkparam_templates - scanned_templates)}".ljust(120), end = '\r', file=sys.stderr)
            if has_subcats or page_count:
                all_children_empty = False
                #print(template_name)
                continue

            empty_count += 1
            #print(": [[:" + c_cat.title() + "]]")
            #continue
            #print("empty:", list(c_cat.articles()), c_cat.title(), " "*20, file=sys.stderr)

            if not update(template_name):
                all_children_empty = False
                continue

            remove_category(c_cat.title())

        if all_children_empty:
            remove_category(p_cat.title())
            #print(": [[:" + p_cat.title() + "]]")
            #print("empty:", list(c_cat.articles()), c_cat.title(), " "*20, file=sys.stderr)


    print(f"{count} categories checked, {empty_count} empty, {total_warnings} total warnings".ljust(120), file=sys.stderr)

    missing_categories = checkparam_templates - scanned_templates
    print(f"Processing {len(missing_categories)} templates that use checkparams|warn but don't have a corresponding category")
    assert scanned_templates, "Don't run this without first scanning categories to check for existing errors"
    for template_name in sorted(checkparam_templates - scanned_templates):
        update(template_name)

    print(f"{count} categories checked, {empty_count} empty, {total_warnings} total warnings".ljust(120), file=sys.stderr)


def scan_templates():
    search_query = r'insource:/\{\{\#invoke:checkparams\|warn[}|]/'
    namespace = 10 # Templates:

    results = site.search(search_query, namespaces=namespace)

    # Iterate over each search result
    for page in results:
        template_name = page.title()
        if template_name in scanned_templates:
            continue

        cat_name = f"Category:Pages using invalid parameters when calling {template_name}"
        cat = pywikibot.Category(site, cat_name)
        if any(cat.members()):
            continue
            print("not empty")
        else:
            if update(template_name):
                print("updated", template_name)
                remove_category(cat_name)


def main():
    scan_categories()
    #scan_templates()


    print(r"""Also consider running:\
./scripts/wikifix --fix rq_template -ns:10 -search:"intitle:/^RQ:/ insource:/\{quote-/ -insource:/checkparams/ -intitle:/\/documentation/"
./scripts/wikifix --fix r_template -ns:10 -search:"intitle:/^R:/ insource:/\{cite-/ -insource:/checkparams/ -intitle:/\/documentation/"
""")

if __name__ == "__main__":
    main()
