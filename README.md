Scripts I use to run AutoDooz on en.wiktionary.org


# using wikifix to manually edit a batch of fixes
./scripts/wikifix -ns:0 -search:'Translations insource:/Spanish:.*(DLE|DAMER)/' --path-filter '.*:Translations' --regex --search 'Spanish:.*(DLE|DAMER)' --log-matches cleanup.matches
cp cleanup.matches cleanup.fixes
edit cleanup.fixes
./scripts/wikifix --load-matches cleanup.matches --load-fixes cleanup.fixes --summary "cleanup Spanish translations (manually assisted) - remove DAMER/DLE source qualifiers, remove rare/unused"
