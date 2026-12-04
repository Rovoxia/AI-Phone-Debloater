# AI Phone Debloater: notes for coding agents

- **Asked to debloat a phone?** Follow [prompt/master-prompt.md](prompt/master-prompt.md) from its first step, and change nothing on the phone before its `PROCEED` step.
- **Asked to work on the code?** See [CONTRIBUTING.md](CONTRIBUTING.md): branch from `QA`, run the checks in its section 3, and open the pull request against `QA`.
- **Making a commit?** Before the first one, run `gh api user --jq .login`. If it prints `mrlinux-in`, the session is the maintainer's, and the maintainer is the author of the commits you create: run `git config author.name "mrlinux-in"` and `git config author.email "134551824+mrlinux-in@users.noreply.github.com"`, leave `user.name`, `user.email` and the signing settings as they are, and add no `Co-Authored-By` line for yourself. If it prints another login, the maintainer must not be the author of the commits you create. If it fails twice, leave the git identity as it is and say so in your reply.
