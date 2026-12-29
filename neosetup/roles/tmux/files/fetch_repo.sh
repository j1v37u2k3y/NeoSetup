#!/bin/sh
# Put a git repository at $DEST without ever prompting. Run by tasks/upstream.yml,
# which passes the parameters through the environment.
#
#   REPO_URL    https URL to clone
#   DEST        where the checkout belongs
#   VERSION     full commit to check out; empty means "any commit will do"
#   TIME_LIMIT  seconds the clone may take before it is killed
#   ASIDE_DIR   anything unusable found at DEST is moved here, never deleted
#
# Prints FETCHED when it changed something and nothing when DEST was already right.
set -eu

# No terminal, GUI or keychain may be consulted: these are public repositories.
# Apple's git waits on the osxkeychain helper when there is no login keychain.
export GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=true
export GIT_SSH_COMMAND='ssh -o BatchMode=yes -o ConnectTimeout=10'

# macOS has no timeout(1). git runs in its own process group so that the helpers
# it starts are killed with it.
limited() {
  perl -e '
    my $limit = shift;
    defined(my $pid = fork) or die "fork: $!\n";
    if (!$pid) { setpgrp(0, 0); exec @ARGV; die "$ARGV[0]: $!\n"; }
    $SIG{ALRM} = sub {
      kill "KILL", -$pid;
      waitpid $pid, 0;
      print STDERR "Gave up after $limit seconds: @ARGV\n";
      exit 124;
    };
    alarm $limit;
    waitpid $pid, 0;
    exit($? & 127 ? 1 : $? >> 8);
  ' "$TIME_LIMIT" "$@" </dev/null
}

name=$(basename "$DEST")

is_right() {
  head=$(git --git-dir="$DEST/.git" rev-parse -q --verify 'HEAD^{commit}' 2>/dev/null) || return 1
  if [ -n "$VERSION" ]; then
    [ "$head" = "$VERSION" ] && git -C "$DEST" diff --quiet HEAD --
  else
    # A plugin is known by its name only, so a fork's checkout looks the same.
    # tpm clones from https://git::@github.com/<owner>/<name>: compare the tail.
    origin=$(git --git-dir="$DEST/.git" config --get remote.origin.url) || return 1
    case "${origin%.git}" in
      *"${REPO_URL#https://github.com}") return 0 ;;
      *) return 1 ;;
    esac
  fi
}

if is_right; then
  exit 0
fi

# Clone beside the destination and rename, so an interrupted or timed-out clone
# can never be mistaken for a finished one.
parent=$(dirname "$DEST")
partial="$parent/.neosetup-partial-$name"
mkdir -p "$parent"
rm -rf "$partial"
limited git -c credential.helper= clone --quiet --recursive "$REPO_URL" "$partial"
if [ -n "$VERSION" ]; then
  git -C "$partial" checkout --quiet --detach "$VERSION"
fi

if [ -e "$DEST" ] || [ -L "$DEST" ]; then
  mkdir -p "$ASIDE_DIR"
  aside="$ASIDE_DIR/$name.$(date +%s)"
  mv "$DEST" "$aside"
  echo "Moved the previous $DEST to $aside"
fi
mv "$partial" "$DEST"
echo "FETCHED $REPO_URL"
