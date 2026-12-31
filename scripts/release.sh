#!/bin/sh
# What has to be put right before a release: places left empty, any other comment left in a page, words that are only
# true before it, and GitHub's private report form turned off. scripts/gate.sh does not run this, because the places
# are filled at release.
set -eu
cd "$(dirname "$0")/.."
for file in README.md CHANGELOG.md SECURITY.md docs/agents.md .github/ISSUE_TEMPLATE/bug.yml \
    .github/ISSUE_TEMPLATE/config.yml; do
    test -f "$file" || { echo "FAILED: $file is missing"; exit 1; }
done
pages=$(find ./*.md docs evals .github kinsmith/start -type f \( -name '*.md' -o -name '*.yml' \))
status=0
# shellcheck disable=SC2086  # no page has a space in its name
grep -n -i -e '<!--' -e 'not released yet' -e 'no licen[cs]e has been chosen' -e 'first version for testers' \
    $pages || status=$?
case $status in
    0) echo "FAILED: put these right before a release"; exit 1 ;;
    1) echo "Every place is filled" ;;
    *) echo "FAILED: the pages could not be read"; exit 1 ;;
esac

# SECURITY.md names GitHub's private report form as the only way to report a fault in private. Only a public repository
# has one, and only gh, signed in, can be asked about it here.
repo=$(sed -n 's|.*github\.com/\([^/]*/[^/]*\)/security/advisories/new.*|\1|p' SECURITY.md | head -n 1)
seen=
test -z "$repo" || seen=$(gh repo view "$repo" --json visibility --jq .visibility 2>/dev/null) || seen=
if [ "$seen" != PUBLIC ]; then
    echo "Check by hand, once ${repo:-the repository in SECURITY.md} is public: under Settings, Advanced Security," \
        "Private vulnerability reporting must be on."
    exit 0
fi
on=$(gh api "repos/$repo/private-vulnerability-reporting" --jq .enabled) || on=
case $on in
    true) echo "The private report form is on" ;;
    false) echo "FAILED: turn on Private vulnerability reporting for $repo, or SECURITY.md sends reports nowhere"; exit 1 ;;
    *) echo "FAILED: GitHub did not say whether the private report form of $repo is on"; exit 1 ;;
esac
