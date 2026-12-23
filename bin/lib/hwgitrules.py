"""The git rules of the guards: which subcommand a command line runs and where, which forms only read (GIT_READS), and
what makes git run a program or name a path. It rests on hwshell, which never imports it."""

import os
import re
from pathlib import Path

from hwshell import abbreviates, unresolved


def git_command(words, cwd):
    """(subcommand, its arguments, repo dir) of a `git ...` command, skipping global options. The repo dir follows
    `-C`, `--git-dir` and `--work-tree`; None when it cannot be known (a relative path from an unknown directory)."""
    i, target = 1, cwd

    def moved(path):
        if os.path.isabs(os.path.expanduser(path)):
            return path
        return None if target is None else str(Path(target) / path)

    while i < len(words):
        w = words[i]
        if w in ("-C", "--git-dir", "--work-tree") and i + 1 < len(words):
            target = moved(words[i + 1])
            i += 2
        elif w.startswith(("--git-dir=", "--work-tree=")):
            target = moved(w.split("=", 1)[1])
            i += 1
        elif w == "-c" and i + 1 < len(words):
            i += 2
        elif w.startswith("-"):
            i += 1
        else:
            return w, words[i + 1 :], target
    return None, [], target


# git commands that only read. Anything else run in a repo the coordinator may not change is refused (hw-pretool).
# It is an allow list strict by construction, so a writing form nobody thought of is refused too:
#   * global options: only GIT_GLOBAL_FLAGS (none takes a value) and `-C <dir>` (the dir is where the guard checks);
#     `-c`, `--config-env`, `--exec-path`, `--git-dir` ... are refused (a config value can name a program to run);
#   * the subcommand is the first word after them, and a listing word (`list`, `show`, `get`, `--list` ...) comes right
#     after the subcommand;
#   * every option after that is in the form's own set: an exact spelling that takes no value, `--opt=<value>` only for
#     the names listed, or an attached short form (`-5`, `-n5`). An option that takes the next word as its value is
#     never listed, so no word can be swallowed: a write can never pass as a read's option value;
#   * positional words only where the read takes them, and only as many.
# No listed option names a program to run (`--upload-pack`, `--exec`, `--ext-diff`, `--textconv`, `--output`, `-O` ...).
# Some harmless reads are refused (`git log -n 5`: write `-n5`; `git grep -e x`: write `git grep x`).
GIT_GLOBAL_FLAGS = {"--no-pager", "-P", "--no-optional-locks", "--literal-pathspecs", "--no-replace-objects", "--version", "--help"}
ANY = None  # any number of positional words


class ReadForm:
    """One read form of a subcommand: its no-value options, the `--name=` options, attached short forms (regex), and
    how many positional words it takes (ANY, or a count) and what they look like (regex)."""

    def __init__(self, flags=(), values=(), attached=(), positionals=0, names=r".+"):
        self.flags, self.values = frozenset(flags), frozenset(values)
        self.attached = re.compile("|".join(attached)) if attached else None
        self.positionals, self.names = positionals, re.compile(names)

    def problem(self, args):
        """Why `args` are not this read, in words the caller can act on; None when they are."""
        positional, ended = [], False
        for a in args:
            if ended or not a.startswith("-") or a == "-":
                positional.append(a)
            elif a == "--":
                ended = True
            elif not (a in self.flags or a.split("=", 1)[0] in self.values and "=" in a or self.attached and self.attached.fullmatch(a)):
                return (
                    f"`{a}` is not an option the guard takes here. It takes an option only in a form that cannot "
                    f"swallow the next word: its value attached (`-n5`, `-U5`, `--grep=x`, `--format=%h`), short "
                    f"options one by one (`-s -n`), the listing word right after the subcommand (`branch --list -v x`)"
                )
        if self.positionals is not ANY and len(positional) > self.positionals:
            return (
                f"`{positional[self.positionals]}` is one name too many for the reading form"
                if self.positionals
                else f"the reading form takes no name, so `{positional[0]}` makes it a write"
            )
        if bad := next((p for p in positional if not self.names.fullmatch(p)), None):
            return f"`{bad}` is not a name the reading form takes (a ref's reflog: `reflog show <ref>`; a config key: `section.name`)"
        return None

    def reads(self, args):
        return self.problem(args) is None

    def __or__(self, other):
        return ReadForm(self.flags | other.flags, self.values | other.values, [p.pattern for p in (self.attached, other.attached) if p], ANY)


def _both(*names):
    """`--x` and `--no-x` for each name."""
    return {f"--{p}{n}" for n in names for p in ("", "no-")}


DIFF = ReadForm(
    set(
        "-p -u --patch -s --no-patch --raw --patch-with-raw --patch-with-stat --stat --shortstat --numstat --compact-summary --summary --name-only "
        "--name-status --dirstat --cumulative -z --full-index --binary --abbrev --no-abbrev -B -M -C -D --irreversible-delete --find-copies-harder "
        "--find-renames --find-copies --no-renames --check -R --text -a --minimal --patience --histogram -w --ignore-all-space -b "
        "--ignore-space-change --ignore-space-at-eol --ignore-cr-at-eol --ignore-blank-lines --function-context -W --exit-code --quiet --no-prefix "
        "--default-prefix --no-ext-diff --no-textconv --ita-invisible-in-index --ita-visible-in-index --pickaxe-all --pickaxe-regex --word-diff "
        "--color-words --color-moved --no-color-moved --color-moved-ws --no-color-moved-ws --indent-heuristic --no-indent-heuristic --relative "
        "--no-relative --cached --staged --merge-base --no-index --submodule --ignore-submodules --cc -m -c --combined-all-paths --remerge-diff "
        "--diff-merges --no-diff-merges -t -r --root --stdin".split()
    )
    | _both("color", "rename-empty"),
    set(
        "--stat --stat-width --stat-name-width --stat-graph-width --stat-count --dirstat --abbrev --unified --inter-hunk-context --diff-algorithm "
        "--diff-filter --color --word-diff --word-diff-regex --color-words --color-moved --color-moved-ws --relative --src-prefix --dst-prefix "
        "--line-prefix --find-renames --find-copies --break-rewrites --submodule --ignore-submodules --diff-merges --anchored --ws-error-highlight "
        "--output-indicator-new --output-indicator-old --output-indicator-context --max-depth".split()
    ),
    [r"-U\d+", r"-[MCB]\d+%?", r"-l\d+", r"-S.+", r"-G.+"],
    ANY,
)
LOG = DIFF | ReadForm(
    set(
        "--oneline --graph --all --branches --tags --remotes --decorate --no-decorate --clear-decorations --source --no-source --first-parent "
        "--merges --no-merges --reverse --topo-order --date-order --author-date-order --abbrev-commit --no-abbrev-commit --full-history "
        "--simplify-merges --simplify-by-decoration --dense --sparse --ancestry-path --left-right --left-only --right-only --cherry-pick "
        "--cherry-mark --cherry --boundary --follow --no-walk --do-walk --relative-date --parents --children --full-diff --log-size -q --use-mailmap "
        "--no-use-mailmap --mailmap --no-mailmap --not --all-match --invert-grep -i --regexp-ignore-case -E --extended-regexp -F --fixed-strings -P "
        "--perl-regexp --basic-regexp --count --objects --objects-edge --no-object-names --reflog --walk-reflogs -g --single-worktree --show-pulls "
        "--remove-empty --no-min-parents --no-max-parents --show-linear-break --notes --no-notes --standard-notes --no-standard-notes --expand-tabs "
        "--no-expand-tabs --bisect --in-commit-order --timestamp --header".split()
    ),
    set(
        "--max-count --skip --since --after --until --before --since-as-filter --author --committer --grep --grep-reflog --format --pretty --date "
        "--decorate --decorate-refs --decorate-refs-exclude --branches --tags --remotes --glob --exclude --min-parents --max-parents --encoding "
        "--notes --expand-tabs --show-linear-break --abbrev --ancestry-path".split()
    ),
    [r"-\d+", r"-n\d+"],
    ANY,
)


def _read(flags=(), values=(), attached=(), positionals=ANY, names=r".+"):
    return ReadForm(flags, values, attached, positionals, names)


STATUS = _read(
    set(
        "-s --short -b --branch --show-stash --porcelain --long -z --null -v --verbose -u --untracked-files --ignored --no-renames --renames -M "
        "--find-renames".split()
    )
    | _both("ahead-behind", "column"),
    {"--porcelain", "--untracked-files", "--ignored", "--ignore-submodules", "--column", "--find-renames"},
    [r"-u(all|normal|no)", r"-M\d+%?"],
)
BRANCH_LIST = set(
    "-a --all -r --remotes -v -vv --verbose -i --ignore-case --show-current --merged --no-merged --contains --no-contains --omit-empty --no-omit-empty".split()
) | _both("color", "column", "abbrev")
TAG_LIST = {"-i", "--ignore-case", "--merged", "--no-merged", "--contains", "--no-contains", "--omit-empty", "--no-omit-empty", "-n"} | _both("color", "column")
LIST_VALUES = {"--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--sort", "--format", "--color", "--column", "--abbrev"}
CONFIG_SCOPE = set(
    "--global --system --local --worktree --includes --no-includes --show-origin --show-scope -z --null --name-only --bool --int --bool-or-int "
    "--path --expiry-date".split()
)
CONFIG_VALUES = {"--file", "--blob", "--type", "--default", "--value", "--url"}
CONFIG_KEY = r"[^.\s=]+\..+"  # a config key always has a section: `user.name`; `edit` or `set` never matches

# subcommand -> {listing word, or None for the bare form: the read form of the words after it}
GIT_READS = {
    "status": {None: STATUS},
    "log": {None: LOG},
    "show": {None: LOG},
    "whatchanged": {None: LOG},
    "rev-list": {None: LOG},
    "shortlog": {None: LOG | _read({"-n", "--numbered", "-s", "--summary", "-e", "--email", "-c", "--committer"}, {"--group", "--format"})},
    "diff": {None: DIFF},
    "diff-tree": {None: DIFF},
    "diff-index": {None: DIFF},
    "diff-files": {None: DIFF},
    "rev-parse": {
        None: _read(
            set(
                "--abbrev-ref --short --verify --quiet -q --show-toplevel --git-dir --absolute-git-dir --git-common-dir --is-inside-work-tree "
                "--is-inside-git-dir --is-bare-repository --is-shallow-repository --show-prefix --show-cdup --show-superproject-working-tree --symbolic "
                "--symbolic-full-name --all --branches --tags --remotes --sq --not --revs-only --no-revs --flags --no-flags --default --show-object-format "
                "--show-ref-format".split()
            ),
            set(
                "--short --abbrev-ref --branches --tags --remotes --glob --exclude --since --after --until --before --show-object-format --disambiguate".split()
            ),
        )
    },
    "ls-files": {
        None: _read(
            set(
                "-c --cached -d --deleted -m --modified -o --others -i --ignored -s --stage -u --unmerged -k --killed -z -t -v -f --directory "
                "--no-empty-directory --eol --full-name --exclude-standard --error-unmatch --debug --recurse-submodules --deduplicate --sparse --resolve-undo "
                "--abbrev".split()
            ),
            {"--exclude", "--exclude-per-directory", "--abbrev", "--format"},
        )
    },
    "ls-tree": {
        None: _read(
            {"-d", "-r", "-t", "-l", "--long", "-z", "--name-only", "--name-status", "--object-only", "--full-name", "--full-tree", "--abbrev"},
            {"--abbrev", "--format"},
        )
    },
    "cat-file": {
        None: _read(
            set(
                "-t -s -e -p --batch-all-objects --unordered --follow-symlinks -Z --allow-unknown-type --use-mailmap --no-use-mailmap --mailmap --no-mailmap".split()
            )
        )
    },
    "blame": {
        None: _read(
            set(
                "-b --root --show-stats -l -t -s -e --show-email -n --show-name --show-number -f -p --porcelain --line-porcelain -c --incremental --progress "
                "--no-progress -w --minimal --abbrev -M -C --color-lines --color-by-age".split()
            ),
            {"--abbrev", "--date"},
            [r"-L.+", r"-M\d+", r"-C\d+"],
        )
    },
    "grep": {
        None: _read(
            set(
                "-i --ignore-case -w --word-regexp -v --invert-match -n --line-number --column -l --files-with-matches --name-only -L --files-without-match "
                "-c --count -h -H --full-name -E --extended-regexp -F --fixed-strings -G --basic-regexp -P --perl-regexp -z --null -o --only-matching -q "
                "--quiet --cached --untracked --no-index --exclude-standard --no-exclude-standard --recurse-submodules -a --text -I --break --heading -p "
                "--show-function -W --function-context --all-match --and --or --not ( ) -r --recursive --no-recursive --color --no-color".split()
            ),
            {"--max-depth", "--color", "--threads", "--max-count"},
            [r"-\d+", r"-[ABCm]\d+"],
        )
    },
    "for-each-ref": {
        None: _read(
            {"--shell", "--perl", "--python", "--tcl", "--omit-empty", "--ignore-case", "--include-root-refs"},
            {"--count", "--sort", "--format", "--points-at", "--merged", "--no-merged", "--contains", "--no-contains", "--exclude", "--start-after"},
        )
    },
    "merge-base": {None: _read({"-a", "--all", "--octopus", "--independent", "--is-ancestor", "--fork-point"})},
    "ls-remote": {
        None: _read({"-q", "--quiet", "-t", "--tags", "-b", "--branches", "-h", "--heads", "--refs", "--get-url", "--exit-code", "--symref"}, {"--sort"})
    },
    "describe": {
        None: _read(
            {"--all", "--tags", "--contains", "--long", "--always", "--first-parent", "--exact-match", "--debug"},
            {"--abbrev", "--candidates", "--match", "--exclude"},
        )
    },
    "show-ref": {
        None: _read(
            {"--head", "--verify", "--exists", "--branches", "--heads", "--tags", "-d", "--dereference", "-s", "--hash", "-q", "--quiet", "--abbrev"},
            {"--hash", "--abbrev"},
        )
    },
    "name-rev": {None: _read({"--tags", "--all", "--name-only", "--undefined", "--no-undefined", "--always"}, {"--refs", "--exclude"})},
    "check-ignore": {None: _read({"-q", "--quiet", "-v", "--verbose", "-n", "--non-matching", "--no-index", "-z"})},
    "count-objects": {None: _read({"-v", "--verbose", "-H", "--human-readable"}, positionals=0)},
    "version": {None: _read({"--build-options"}, positionals=0)},
    "help": {
        None: _read(
            {"-a", "--all", "-g", "--guides", "--config", "--user-interfaces", "--developer-interfaces", "--no-external-commands", "--no-aliases", "--verbose"}
        )
    },
    "branch": {None: _read(BRANCH_LIST, LIST_VALUES, positionals=0), "--list": _read(BRANCH_LIST, LIST_VALUES), "-l": _read(BRANCH_LIST, LIST_VALUES)},
    "tag": {
        None: _read(TAG_LIST, LIST_VALUES, [r"-n\d+"], positionals=0),
        "--list": _read(TAG_LIST, LIST_VALUES, [r"-n\d+"]),
        "-l": _read(TAG_LIST, LIST_VALUES, [r"-n\d+"]),
    },
    "worktree": {"list": _read({"-v", "--verbose", "--porcelain", "-z"}, {"--expire"}, positionals=0)},
    "stash": {
        "list": ReadForm(LOG.flags, LOG.values, [LOG.attached.pattern], 0),
        "show": ReadForm(DIFF.flags | {"--include-untracked", "--only-untracked", "--no-include-untracked"}, DIFF.values, [DIFF.attached.pattern], 1),
    },
    "remote": {None: _read({"-v", "--verbose"}, positionals=0), "show": _read({"-n"}), "get-url": _read({"--push", "--all"}, positionals=1)},
    "config": {
        "get": _read(CONFIG_SCOPE | {"--all", "--regexp", "--fixed-value"}, CONFIG_VALUES, positionals=1),
        "list": _read(CONFIG_SCOPE, CONFIG_VALUES, positionals=0),
        "--get": _read(CONFIG_SCOPE | {"--fixed-value"}, CONFIG_VALUES, positionals=2),
        "--get-all": _read(CONFIG_SCOPE | {"--fixed-value"}, CONFIG_VALUES, positionals=2),
        "--get-regexp": _read(CONFIG_SCOPE | {"--fixed-value"}, CONFIG_VALUES, positionals=2),
        "--get-urlmatch": _read(CONFIG_SCOPE, CONFIG_VALUES, positionals=2),
        "-l": _read(CONFIG_SCOPE, CONFIG_VALUES, positionals=0),
        "--list": _read(CONFIG_SCOPE, CONFIG_VALUES, positionals=0),
        None: _read(positionals=1, names=CONFIG_KEY),
    },  # `git config user.name`
    # a bare `git reflog <word>` reads <word> as a ref unless git knows it as a subcommand, which a later git may add:
    # so only a word that cannot be a subcommand (`HEAD`, `main@{1}`, `refs/heads/x`, `origin/main`); `git reflog show
    # <ref>` reads any ref
    "reflog": {None: _read(positionals=1, names=r"[A-Z_]*HEAD|.*[/@].*"), "show": LOG, "list": _read(positionals=0), "exists": _read(positionals=1)},
    "notes": {None: _read(positionals=0), "list": _read(positionals=1), "show": _read(positionals=1)},
}


# In a repo the coordinator may change, what still makes git run a program named on the command line: a subcommand
# that takes one (GIT_RUNS: the word after it that makes it so, or None for any use), an option that names one, and
# a config key other than GIT_CONFIG_SET (an alias, an editor, a pager, a filter, a hook path ... is a program).
GIT_RUNS = {
    "filter-branch": None,
    "difftool": None,
    "mergetool": None,
    "send-email": None,
    "instaweb": None,
    "daemon": None,
    "web--browse": None,
    "bisect": "run",
    "submodule": "foreach",
    "rebase": "-x",
    "clone": "-u",
}
GIT_RUN_OPTIONS = ("--exec", "--upload-pack", "--receive-pack", "--extcmd", "--open-files-in-pager")  # and `-O<pager>`
GIT_CONFIG_SET = {"user.name", "user.email"}


def git_runs_a_program(sub, args):
    """Why `git <sub> <args>` runs a program named on the command line or sets configuration that names one, or
    None. Configuration already in the repo or the user's files is not seen here."""
    if sub in GIT_RUNS:
        word = GIT_RUNS[sub]  # a short option may hold its value and stand in a group (`-x<cmd>`, `-qx<cmd>`); `run` and `foreach` are words of their own
        if word is None or word in args or (word.startswith("-") and any(re.fullmatch(rf"-[A-Za-z]*{word[1]}.*", a, re.S) for a in args)):
            return f"`git {sub}{' ' + word if word else ''}` runs a program for each commit or file"
    if option := next((a for a in args if a.startswith("-O") or abbreviates(a, GIT_RUN_OPTIONS)), None):
        return f"`{option}` names a program for git to run"
    if sub == "config" and git_read_problem(["git", sub, *args]):
        keys = [a for a in args if not a.startswith("-") and a not in ("set", "unset", "edit", "rename-section", "remove-section")]
        if "edit" in args or "--edit" in args or "-e" in args or not keys or keys[0] not in GIT_CONFIG_SET:
            return (
                "`git config` here would set a key that can name a program for git to run (an alias, an editor, a "
                "pager, a filter); the guard lets it set only `user.name` and `user.email`"
            )
    return None


def git_global_problem(words):
    """(why a global option of the `git ...` command is not one the guard takes, or None; the index of the
    subcommand). It takes GIT_GLOBAL_FLAGS and `-C <dir>`: `-c`, `--config-env`, `--exec-path` and the like can name a
    program for git to run."""
    i = 1
    while i < len(words) and words[i].startswith("-"):
        if words[i] == "-C" and i + 1 < len(words):
            i += 2
        elif words[i] in GIT_GLOBAL_FLAGS:
            i += 1
        else:
            return (
                f"`{words[i]}` may not stand before the subcommand (only `-C <dir>`, `--no-pager`, `-P`, "
                f"`--no-optional-locks`, `--literal-pathspecs`, `--no-replace-objects`)"
            ), i
    return None, i


def git_read_problem(words):
    """Why the whole `git ...` command is not a known read, in words the caller can act on; None when it is one: no
    global option but the ones `git_global_problem` takes, then the subcommand, a listing word right after it when it
    has listing forms, and only that form's options and positional words (GIT_READS)."""
    problem, i = git_global_problem(words)
    if problem:
        return problem
    if i >= len(words):
        return None  # `git --version` and the like
    sub, args, forms = words[i], words[i + 1 :], GIT_READS.get(words[i], {})
    if args and args[0] in forms:
        return forms[args[0]].problem(args[1:])
    if None in forms:
        return forms[None].problem(args)
    if forms:
        return f"`git {sub}` reads only as `git {sub} {'|'.join(forms)}`, with that word right after `{sub}`"
    return f"`git {sub}` is not a command that only reads"


def git_only_reads(words):
    """Whether the whole `git ...` command only reads (git_read_problem)."""
    return git_read_problem(words) is None


MESSAGE_COMMANDS = {"commit", "tag", "merge", "stash", "notes"}


def git_loose_words(sub, args):
    """The arguments of `git <sub>` that may name a path or an option: all but a message (`-m <text>`, `-am <text>`,
    `--message <text>`, `--message=<text>`), which git takes as text whatever it holds."""
    if sub not in MESSAGE_COMMANDS:
        return list(args)
    message = re.compile(r"-[A-Za-z]*m|--message")
    return [
        a
        for before, a in zip([""] + list(args), args)
        if not (message.fullmatch(before) or a.startswith("--message=") or (message.fullmatch(a) and not unresolved(a)))
    ]


def git_named_paths(args):
    """What among `args` may be a path git writes to: a word or an option's value (`--output=<p>`, `-o<p>`) that
    holds a `/` or starts with `.` or `~`, a `file://` URL as its path. A short option may stand in a group
    (`-qo<p>`), so each tail of such a word that may be its value counts (`short_option_tails`), and so does what
    stands behind a `=` in it (`-c<key>=<p>`). A branch name or another URL resolves inside the repo, so it does no
    harm."""
    for a in args:
        if not a.startswith("-"):
            values = [a]
        elif a.startswith("--"):
            values = a.split("=", 1)[1:]
        else:
            values = short_option_tails(a) + a.split("=", 1)[1:]
        for v in values:
            v = v.removeprefix("file://")
            if "/" in v or v.startswith((".", "~")):
                yield v


def short_option_tails(word):
    """What may be the value attached in the short-option word `word` (`-o<p>`, `-qo<p>`): each tail with only
    option letters before it, since a value begins behind its option's letter and never in its own middle
    (`-m"fix a/b"` names no `/b`). Which letter takes the value the guard does not know, so `-bfeat/x` may also be
    `-t/x` behind four more letters: such a tail from the first `/` on counts only when it can be written
    (`/x` cannot, nor can `/users` or `/usr/bin`; `-qo/Users/<name>/...` can, as can every folder the guards keep).
    Right behind the first letter (`-o/abs/p`) a tail counts whatever it names."""
    letters = len(re.match(r"-[A-Za-z]*", word).group())
    tails = [word[k:] for k in range(2, min(letters, len(word) - 1) + 1)]
    first, further = tails[:1], tails[1:]
    return first + [t for t in further if not t.startswith("/") or can_be_written(t)]


def can_be_written(path):
    """Whether the user running the line can write at the absolute `path`: the path itself when it is there, else the
    nearest folder above it that is. The path is read twice, by its letters with `..` folded and with its links
    resolved, and either reading counts."""
    for place in {os.path.normpath(path), os.path.realpath(path)}:
        while not os.path.lexists(place):
            place = os.path.dirname(place)
        if os.access(place, os.W_OK):
            return True
    return False


def git_places(words, cwd):
    """Every directory the global options of a `git ...` command name: where `-C` leads (git_command), and each
    `--git-dir` and `--work-tree`, which may name two different repos."""
    sub, args, target = git_command(words, cwd)
    head = words[1 : len(words) - len(args) - (sub is not None)]
    named = [t for w, t in zip(head, head[1:]) if w in ("--git-dir", "--work-tree")]
    named += [w.split("=", 1)[1] for w in head if w.startswith(("--git-dir=", "--work-tree="))]
    return [target] + [n if os.path.isabs(os.path.expanduser(n)) or cwd is None else str(Path(cwd) / n) for n in named]
