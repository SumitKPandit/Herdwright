"""The team engine (T483): a teammate is one file, team mode is a setting, and code gives each step to a free teammate who
fits (`bin/lib/hwteam.py`, `bin/hw team`). The picking rule is tested pure, then through `bin/hw team` and `spawn`."""

import json
import unittest
from unittest.mock import patch

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwemployee as emp
import hwlib
import hwteam
import hwvoice
from test_hw_assign import AssignCase

HATS = {"plan", "build", "qa", "review", "analyst"}


def mate(slug, roles="all", status="active", **header):
    """A teammate as `read_team` returns one, without a file."""
    return hwteam.Teammate(slug=slug, name=slug.capitalize(), roles=frozenset(HATS if roles == "all" else roles.split()), status=status, **header)


def work(teammate, tid, hat, status="running", at="2026-12-01 10:00"):
    """One session of a teammate, as the picking rule reads it from the sessions table."""
    return {"teammate": teammate, "task_id": tid, "hat": hat, "status": status, "updated_at": at}


class TeamCase(AssignCase):
    """A profile that can hold a team, with team mode on."""

    def setUp(self):
        super().setUp()
        self.settings(team_mode=True)
        # a started step may start a teammate's fold (T506): never a real one, which would ask the real model
        self.real_team_fold_in_background = self.z.team_fold_in_background
        self.enterContext(patch.object(self.z, "team_fold_in_background"))

    def settings(self, **values):
        (self.profile / "config" / "settings.json").write_text(json.dumps({"runtime": "claude", **values}))

    def teammate(self, slug, roles="all", voice="You are brisk.", **header):
        """Write `team/<slug>.md` (and the folder beside it for her memory) the way the user would."""
        header = {"name": slug.capitalize(), "colour": "teal", "seniority": "mid", "roles": roles, "skills": "", "status": "active"} | header
        (self.profile / "team" / slug).mkdir(parents=True, exist_ok=True)
        (self.profile / "team" / f"{slug}.md").write_text("---\n" + "".join(f"{k}: {v}\n" for k, v in header.items()) + "---\n" + voice + "\n")

    def open_session(self, slug, tid=21, hat="build", status="running"):
        """A session of `slug` on another task, as the sessions table holds one."""
        self.conn.execute(
            "INSERT INTO tasks(id,title,status,created_at,updated_at) SELECT ?,?, 'active','x','x' WHERE NOT EXISTS (SELECT 1 FROM tasks WHERE id=?)",
            (tid, f"T{tid}", tid),
        )
        self.conn.execute(
            "INSERT INTO sessions(task_id,repo,base,branch,worktree,agent,status,hat,teammate,created_at,updated_at) "
            "VALUES (?,'api','main','other','/w',?,?,?,?,'2026-12-01 10:00','2026-12-01 10:00')",
            (tid, f"{slug}-{hat}-t{tid}", status, hat, slug),
        )
        self.conn.commit()
        return self.conn.execute("SELECT MAX(id) FROM sessions").fetchone()[0]

    def close(self, sid):
        self.conn.execute("UPDATE sessions SET status='closed' WHERE id=?", (sid,))
        self.conn.commit()

    def team_command(self, *args, code=0):
        self.output.seek(0)
        self.output.truncate(0)
        if code:
            with self.assertRaises(SystemExit) as e:
                self.z.cmd_team(list(args))
            self.assertEqual(e.exception.code, code)
        else:
            self.z.cmd_team(list(args))
        return self.output.getvalue()


class TeammateFileTests(TeamCase):
    def test_a_file_is_read_into_a_teammate(self):
        self.teammate(
            "maya",
            model="claude-sonnet-5-5",
            effort="high",
            skills="plan-change, implement-change",
            voice="You are warm and precise.\nYou never pad a sentence.",
        )
        [maya] = hwteam.read_team(self.profile)
        self.assertEqual(
            (maya.slug, maya.name, maya.colour, maya.seniority, maya.model, maya.effort, maya.status),
            ("maya", "Maya", "teal", "mid", "claude-sonnet-5-5", "high", "active"),
        )
        self.assertEqual(maya.roles, HATS)
        self.assertEqual(maya.skills, ("plan-change", "implement-change"))
        self.assertEqual(maya.voice_card, "You are warm and precise.\nYou never pad a sentence.")

    def test_each_bad_file_is_named_with_its_problem(self):
        self.teammate("maya")
        self.teammate("badrole", roles="build, juggler")
        self.teammate("badlevel", seniority="guru")
        self.teammate("badeffort", effort="extreme")
        self.teammate("maya2", name="Maya")
        (self.profile / "team" / "noname.md").write_text("---\ncolour: teal\nroles: all\n---\nHi\n")
        (self.profile / "team" / "Bad_Slug.md").write_text("---\nname: Bad\nroles: all\n---\nHi\n")
        (self.profile / "team" / "open.md").write_text("---\nname: Open\nroles: all\nYou never close.\n")
        problems = dict(hwteam.check_team(self.profile, "claude"))
        for name, words in (
            ("badrole.md", "juggler"),
            ("badlevel.md", "guru"),
            ("badeffort.md", "extreme"),
            ("maya2.md", "Maya"),
            ("noname.md", "name"),
            ("Bad_Slug.md", "handle"),
            ("open.md", "---"),
        ):
            self.assertIn(words, problems.get(name, ""), name)
        self.assertNotIn("maya.md", problems)
        said = self.team_command("check", code=1)
        for name in problems:
            self.assertIn(name, said)
        listed = self.team_command("list")
        self.assertIn("Maya", listed)
        for name in problems:
            self.assertIn(f"{name}: not valid", listed)  # nothing is skipped silently

    def test_no_team_folder_is_an_empty_team_and_creates_nothing(self):
        self.assertEqual(hwteam.read_team(self.profile), [])
        self.assertEqual(hwteam.check_team(self.profile, "claude"), [])
        self.assertIn("no team", self.team_command("list"))
        self.team_command("check")
        self.assertFalse((self.profile / "team").exists())

    def test_an_edit_by_hand_is_read_at_once(self):
        self.teammate("maya")
        self.assertEqual(hwteam.read_team(self.profile)[0].status, "active")
        self.teammate("maya", status="paused")
        self.assertEqual(hwteam.read_team(self.profile)[0].status, "paused")


class PickingRuleTests(unittest.TestCase):
    def pick(self, team, history, hat, tid=9, pins=None):
        return hwteam.pick_teammate(team, history, tid, hat, pins or {})

    def test_a_step_goes_only_to_a_teammate_whose_roles_include_it(self):
        team = [mate("maya", "build"), mate("ben", "review"), mate("cara")]
        build, review = self.pick(team, [], "build"), self.pick(team, [], "review")
        self.assertEqual((build.outcome, review.outcome), ("pick", "pick"))
        self.assertIn(build.teammate, {"maya", "cara"})
        self.assertIn(review.teammate, {"ben", "cara"})
        self.assertIn("build", build.reason)
        self.assertIn("review", review.reason)

    def test_nobody_free_the_step_waits_and_no_teammate_is_invented(self):
        team = [mate("ben", "review")]
        for status in ("running", "waiting_user", "finished"):
            answer = self.pick(team, [work("ben", 30, "build", status)], "review")
            self.assertEqual((answer.outcome, answer.teammate), ("wait", None), status)
        for status in ("closed", "failed"):
            self.assertEqual(self.pick(team, [work("ben", 30, "build", status)], "review").teammate, "ben", status)

    def test_nobody_picks_their_own_build_for_review_or_qa(self):
        team = [mate("maya"), mate("ben"), mate("cara")]
        built = [
            work("maya", 9, "build", "closed", "2026-11-01 10:00"),
            work("maya", 9, "build", "closed", "2026-11-02 10:00"),  # a handed-over build too
            work("ben", 30, "build", "closed", "2026-12-01 10:00"),
            work("cara", 31, "build", "closed", "2026-12-01 11:00"),
        ]
        for hat in ("review", "qa"):
            answer = self.pick(team, built, hat)
            self.assertEqual(answer.outcome, "pick")
            self.assertIn(answer.teammate, {"ben", "cara"}, hat)  # maya is the longest idle: the tie-break alone would say her

    def test_a_parked_session_frees_its_teammate(self):
        """T500: a session that waits on the user or on Herdwright (its teammate's `parked` state: see hw/team.py:
        team_facts) leaves her free for another step; the reason says so."""
        team = [mate("maya", "build")]
        answer = self.pick(team, [work("maya", 30, "build", "parked")], "build", tid=31)
        self.assertEqual((answer.outcome, answer.teammate), ("pick", "maya"))
        self.assertIn("parked", answer.reason)
        for pins in ({}, {"build": "maya"}):
            self.assertEqual(self.pick(team, [work("maya", 30, "build", "parked")], "build", tid=31, pins=pins).teammate, "maya")

    def test_a_builder_never_takes_the_review_of_her_parked_build(self):
        team = [mate("maya"), mate("ben")]
        built = [work("maya", 9, "build", "parked")]
        for hat in ("review", "qa"):
            self.assertEqual(self.pick(team, built, hat).teammate, "ben", hat)
            self.assertEqual(self.pick(team, built, hat, pins={hat: "maya"}).outcome, "refuse", hat)

    def test_a_team_of_one_builds_but_cannot_review_her_own_work(self):
        team, built = [mate("maya")], [work("maya", 9, "build", "closed")]
        refused = self.pick(team, built, "review")
        self.assertEqual((refused.outcome, refused.teammate), ("refuse", None))
        self.assertIn("built", refused.reason)
        for hat in ("plan", "build", "analyst"):
            self.assertEqual(self.pick(team, built, hat).teammate, "maya", hat)

    def test_no_teammate_with_the_role_is_a_refusal_not_a_wait(self):
        team = [mate("maya", "build"), mate("ben", "qa", status="paused")]
        refused = self.pick(team, [work("maya", 30, "build")], "qa")
        self.assertEqual(refused.outcome, "refuse")
        self.assertIn("no active teammate has the qa role", refused.reason)

    def test_a_paused_or_leaving_teammate_gets_no_new_step(self):
        team = [mate("maya"), mate("ben", status="paused"), mate("cara", status="leaving")]
        busy = [work("cara", 30, "build"), work("maya", 31, "build")]
        self.assertEqual(self.pick(team, busy, "plan").outcome, "wait")  # only maya may take it, and she is busy
        free = [work("cara", 30, "build", "closed")]
        self.assertEqual(self.pick(team, free, "plan").teammate, "maya")  # cara is free and leaving; ben is free and paused

    def test_among_equals_the_longest_idle_goes_first(self):
        team, history, order = (
            [mate("maya"), mate("ben"), mate("cara")],
            [work("ben", 30, "build", "closed", "2026-12-01 10:00"), work("maya", 31, "build", "closed", "2026-12-02 10:00")],
            [],
        )
        for tid in (40, 41, 42):
            answer = self.pick(team, history, "build", tid)
            order.append(answer.teammate)
            history.append(work(answer.teammate, tid, "build"))  # made busy
        self.assertEqual(order, ["cara", "ben", "maya"])


class PinTests(TeamCase):
    def test_a_pin_is_honoured_and_the_latest_wins(self):
        team = [mate("maya"), mate("ben"), mate("cara")]
        answer = hwteam.pick_teammate(team, [work("maya", 9, "build", "closed")], 9, "review", {"review": "ben"})
        self.assertEqual((answer.outcome, answer.teammate), ("pick", "ben"))
        self.assertIn("pinned", answer.reason)
        self.assertEqual(hwteam.current_pins(["review: ben", "build: maya", "review: cara"]), {"review": "cara", "build": "maya"})
        self.assertEqual(hwteam.current_pins(["review: ben", "review: -"]), {})

    def test_a_pin_that_breaks_the_rule_is_refused_with_its_reason(self):
        self.teammate("maya")
        self.teammate("ben", roles="review", status="paused")
        self.teammate("cara", roles="qa")
        self.open_session("maya", 9, "build", "closed")  # maya built T9
        for hat, slug, words in (("review", "maya", "built"), ("review", "cara", "role"), ("review", "ben", "paused"), ("review", "zoe", "no teammate")):
            said = self.team_command("pin", "T9", hat, slug, code=1)
            self.assertIn(words, said, f"{hat} {slug}")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events WHERE kind='pin'").fetchone()[0], 0)  # a refused pin writes nothing
        team = hwteam.read_team(self.profile)
        history = [work("maya", 9, "build", "closed")]
        answer = hwteam.pick_teammate(team, history, 9, "review", {"review": "maya"})  # pinned before she built it
        self.assertEqual((answer.outcome, answer.teammate), ("refuse", None))
        self.assertIn("built", answer.reason)

    def test_a_pin_and_an_unpin_are_kept_as_events(self):
        self.teammate("maya")
        self.teammate("ben")
        self.team_command("pin", "T20", "review", "ben")
        self.assertIn("ben", self.team_command("pick", "T20", "review"))
        self.team_command("unpin", "T20", "review")
        self.assertEqual([r["text"] for r in self.conn.execute("SELECT text FROM events WHERE kind='pin' ORDER BY id")], ["review: ben", "review: -"])

    def test_pin_and_unpin_say_what_they_did_and_unpin_returns_to_ordinary_picking(self):
        self.teammate("maya")
        self.teammate("ben")
        ordinary = self.team_command("pick", "T20", "review")
        self.assertEqual(self.team_command("pin", "T20", "review", "ben").strip(), "T20 review: pinned to ben")
        self.assertEqual(self.team_command("unpin", "T20", "review").strip(), "T20 review: no longer pinned")
        self.assertEqual(self.team_command("pick", "T20", "review"), ordinary)

    def test_reading_a_pick_or_the_pins_asks_for_no_lock(self):
        self.teammate("ben")
        self.team_command("pick", "T20", "review")
        self.team_command("pins", "--json")
        self.mock_require_lock.assert_not_called()

    def test_a_session_that_is_not_the_coordinator_can_pin_and_unpin(self):  # scenario 2.5 (T509): the app's click is such a session
        self.teammate("maya")
        self.teammate("ben", roles="review")
        self.open_session("maya", 9, "build", "closed")
        self.mock_require_lock.side_effect = SystemExit(1)  # another session holds the coordinator lock
        self.team_command("pin", "T20", "review", "ben")
        self.team_command("unpin", "T20", "review")
        self.assertEqual([r["text"] for r in self.conn.execute("SELECT text FROM events WHERE kind='pin' ORDER BY id")], ["review: ben", "review: -"])
        self.assertIn("built", self.team_command("pin", "T9", "review", "maya", code=1))  # the rule still refuses, and writes nothing
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM events WHERE kind='pin'").fetchone()[0], 2)

    def test_a_pinned_teammate_who_is_busy_is_waited_for(self):
        team = [mate("ben", "review"), mate("cara")]
        answer = hwteam.pick_teammate(team, [work("ben", 30, "build")], 9, "review", {"review": "ben"})  # cara is free and fits
        self.assertEqual((answer.outcome, answer.teammate), ("wait", None))


class PinReadTests(TeamCase):
    """T509: the Board's task detail reads each open task's pins through `team pins --json`; the words of why are the rule's own."""

    def task(self, tid, status="active"):
        self.conn.execute("INSERT INTO tasks(id,title,status,created_at,updated_at) VALUES (?,?,?,'x','x')", (tid, f"T{tid}", status))
        self.conn.commit()

    def pin_events(self, tid, *texts):
        for text in texts:
            self.z.log_event(self.conn, tid, "pin", text)
        self.conn.commit()

    def pins(self):
        return json.loads(self.team_command("pins", "--json"))["pins"]

    def test_the_pins_of_open_tasks_the_latest_wins_and_a_dash_removes(self):  # scenario 1.1
        for slug in ("maya", "ben", "cara"):
            self.teammate(slug)
        self.task(9)
        self.pin_events(9, "review: ben", "build: maya", "review: cara")
        self.pin_events(20, "review: ben", "review: -")
        self.assertEqual(
            [(p["task"], p["hat"], p["teammate"]) for p in self.pins()],
            [("T9", "build", "maya"), ("T9", "review", "cara")],
        )

    def test_each_pin_says_what_it_is_doing_now_in_the_rules_words(self):  # scenario 1.2
        self.teammate("maya")
        self.teammate("ben")
        self.teammate("cara", roles="qa")
        self.task(9)
        self.open_session("ben", 21, "build")  # ben is busy on another task
        self.pin_events(9, "review: ben", "build: maya", "qa: zoe", "plan: cara")
        shown = {p["hat"]: p for p in self.pins()}
        self.assertEqual((shown["review"]["outcome"], shown["review"]["reason"]), ("wait", "pinned to Ben, who is busy"))
        self.assertEqual(shown["build"]["outcome"], "pick")
        self.assertEqual(shown["qa"]["outcome"], "refuse")  # zoe left: the rule's reason
        self.assertEqual(shown["qa"]["reason"], self.team_command("pick", "T9", "qa").strip().split("refused: ", 1)[1])
        self.assertEqual((shown["plan"]["outcome"], shown["plan"]["reason"]), ("refuse", "Cara has no plan role"))

    def test_a_task_that_is_over_shows_none(self):  # scenario 1.3
        self.teammate("ben")
        for tid, status in ((9, "done"), (10, "cancelled"), (11, "active")):
            self.task(tid, status)
            self.pin_events(tid, "review: ben")
        self.assertEqual([p["task"] for p in self.pins()], ["T11"])

    def test_no_pin_no_team_or_team_mode_off_is_an_empty_list_and_nothing_is_written(self):  # scenario 1.4
        self.assertEqual(self.team_command("pins", "--json"), json.dumps({"pins": []}) + "\n")  # no teammate, no pin
        self.teammate("ben")
        self.pin_events(20, "review: ben")
        self.settings()  # team mode off
        before = [tuple(r) for r in self.conn.execute("SELECT * FROM events")], tuple(self.conn.execute("SELECT updated_at FROM tasks").fetchone())
        self.assertEqual(self.pins(), [])
        after = [tuple(r) for r in self.conn.execute("SELECT * FROM events")], tuple(self.conn.execute("SELECT updated_at FROM tasks").fetchone())
        self.assertEqual(before, after)


class TaskModeTests(TeamCase):
    def test_a_running_task_finishes_the_way_it_started(self):
        self.assertTrue(hwteam.is_team_task([], team_mode=True))
        self.assertFalse(hwteam.is_team_task([], team_mode=False))
        self.assertFalse(hwteam.is_team_task([{"teammate": None, "external": 0}], team_mode=True))
        self.assertTrue(hwteam.is_team_task([{"teammate": "maya", "external": 0}], team_mode=False))
        self.assertTrue(hwteam.is_team_task([{"teammate": None, "external": 1}, {"teammate": "maya", "external": 0}], team_mode=False))

    def test_a_worker_task_stays_a_worker_task_when_team_mode_goes_on(self):
        self.settings()  # team mode off
        self.teammate("maya")
        first = self.spawn("build")
        self.finish(first)
        self.settings(team_mode=True)
        second = self.session(self.spawn("review"))
        self.assertEqual((second["teammate"], second["agent"]), (None, "review-t20"))  # picked nobody, named as a worker

    def test_a_team_task_stays_a_team_task_when_team_mode_goes_off(self):
        self.teammate("maya")
        self.teammate("ben")
        first = self.spawn("build")
        builder = self.session(first)["teammate"]
        self.finish(first)
        self.settings()  # team mode off
        reviewer = self.session(self.spawn("review"))["teammate"]
        self.assertIn(reviewer, {"maya", "ben"} - {builder})


class TeamListAsJson(TeamCase):
    """T487: the Settings page lists the team through `team list --json`: what the file says, plus the colour the text omits."""

    def listed(self):
        return json.loads(self.team_command("list", "--json"))

    def test_each_teammate_with_colour_and_each_bad_file_with_its_problem(self):
        self.teammate("maya", seniority="senior", colour="teal", model="claude-sonnet-5-5", effort="high")
        self.teammate("ben", roles="build, qa", status="paused")
        (self.profile / "team" / "noname.md").write_text("---\ncolour: teal\nroles: all\n---\nHi\n")
        listed = self.listed()
        self.assertEqual(
            listed["teammates"],
            [
                {
                    "slug": "ben",
                    "name": "Ben",
                    "colour": "teal",
                    "seniority": "mid",
                    "roles": ["build", "qa"],
                    "status": "paused",
                    "model": None,
                    "effort": None,
                    "open_steps": [],
                    "last_active": False,
                    "level_model": None,
                    "level_effort": None,
                    "skills": [],
                    "tokens_this_month": None,
                    "traits": [],
                    "face": None,
                    "face_file": None,
                    "card_by_hand": True,
                },
                {
                    "slug": "maya",
                    "name": "Maya",
                    "colour": "teal",
                    "seniority": "senior",
                    "roles": sorted(HATS),
                    "status": "active",
                    "model": "claude-sonnet-5-5",
                    "effort": "high",
                    "open_steps": [],
                    "last_active": True,
                    "level_model": None,
                    "level_effort": None,
                    "skills": [],
                    "tokens_this_month": None,
                    "traits": [],
                    "face": None,
                    "face_file": None,
                    "card_by_hand": True,
                },
            ],
        )
        self.assertEqual(listed["problems"], [{"file": "noname.md", "problem": "the header has no `name:`"}])

    def test_json_keeps_every_existing_key_unchanged(self):
        """T510: the month's tokens are one added key; every key `team list --json` had keeps its value."""
        self.teammate("maya", seniority="senior", colour="teal", model="claude-sonnet-5-5", effort="high")
        [maya] = self.listed()["teammates"]
        maya.pop("tokens_this_month", None)  # the key T510 adds
        for added in ("traits", "face", "face_file", "card_by_hand"):  # the keys T505 adds
            maya.pop(added)
        self.assertEqual(
            maya,
            {
                "slug": "maya",
                "name": "Maya",
                "colour": "teal",
                "seniority": "senior",
                "roles": sorted(HATS),
                "status": "active",
                "model": "claude-sonnet-5-5",
                "effort": "high",
                "open_steps": [],
                "last_active": True,
                "level_model": None,
                "level_effort": None,
                "skills": [],
            },
        )

    def month_sessions(self, slug, *sessions):
        """One closed session of `slug` per (task, month offset, start time, tokens or None); the tokens `session_tokens` is made to give."""
        this_month = self.z.now()[:7]
        figures = {}
        for tid, last_month, at, used in sessions:
            sid = self.open_session(slug, tid, "build", "closed")
            month = "2020-01" if last_month else this_month
            self.conn.execute("UPDATE sessions SET created_at=? WHERE id=?", (f"{month}-{at}", sid))
            self.conn.execute("UPDATE tasks SET title=? WHERE id=?", (f"Title of T{tid}", tid))
            figures[sid] = used
        self.conn.commit()
        return patch.object(self.z, "session_tokens", side_effect=lambda s: figures[s["id"]])

    @staticmethod
    def kinds(input, output=0, cache_read=0, cache_write=0):
        return {"input": input, "output": output, "cache_read": cache_read, "cache_write": cache_write}

    def test_each_teammates_month_total_is_the_figure_the_text_list_prints(self):
        """T510 Story 1: the JSON total is the text list's figure, so the app and `hw team list` never disagree."""
        self.teammate("maya")
        with self.month_sessions(
            "maya",
            (30, False, "05 09:00", self.kinds(1000, 200, 5, 7)),
            (31, False, "06 09:00", self.kinds(3000, 300, 10, 20)),
            (32, True, "05 09:00", self.kinds(900000, 9)),
        ):
            [maya] = self.listed()["teammates"]
            line = next(l for l in self.team_command("list").splitlines() if "Maya" in l)
        month = maya["tokens_this_month"]
        four = {"input": 4000, "output": 500, "cache_read": 15, "cache_write": 27}
        self.assertEqual({k: month[k] for k in four}, four)
        self.assertEqual(month["total"], sum(four.values()))
        self.assertIn(self.z.fmt_usage(four), line)

    def test_a_teammate_with_no_counted_tokens_has_null(self):
        """T510 Story 1: nothing counted is null, as the text list says "no tokens counted"."""
        self.teammate("ben")
        self.teammate("iris")
        with self.month_sessions("ben", (30, False, "05 09:00", None)):
            listed = self.listed()["teammates"]
            lines = self.team_command("list").splitlines()
        self.assertEqual({m["slug"]: m["tokens_this_month"] for m in listed}, {"ben": None, "iris": None})
        self.assertTrue(all(l.endswith("no tokens counted") for l in lines))

    def test_the_tasks_of_the_month_are_rows_newest_first_and_add_up_to_the_total(self):
        """T510 Story 2: one row per task, her sessions of it summed, the task started latest first."""
        self.teammate("maya")
        sessions = [
            (40, False, "03 09:00", self.kinds(1000, 100)),  # the plan session of T40
            (41, False, "09 09:00", self.kinds(2000, 50, 4, 6)),
            (40, False, "04 09:00", self.kinds(500, 10, 1, 2)),  # the build session of T40
        ]
        with self.month_sessions("maya", *sessions):
            [maya] = self.listed()["teammates"]
        month = maya["tokens_this_month"]
        self.assertEqual(
            month["tasks"],
            [{"task": 41, "title": "Title of T41", "tokens": 2060}, {"task": 40, "title": "Title of T40", "tokens": 1613}],
        )
        self.assertEqual(sum(row["tokens"] for row in month["tasks"]), month["total"])

    def test_uncounted_and_earlier_month_sessions_make_no_row(self):
        """T510 Story 2: a task with only uncounted sessions, or only earlier months, has no row."""
        self.teammate("maya")
        with self.month_sessions("maya", (50, False, "05 09:00", None), (51, True, "05 09:00", self.kinds(700)), (52, False, "06 09:00", self.kinds(10))):
            [maya] = self.listed()["teammates"]
        self.assertEqual([row["task"] for row in maya["tokens_this_month"]["tasks"]], [52])

    def test_a_teammates_skills_are_listed_none_is_an_empty_list(self):
        """T488 Story 3: the Team view shows skills, so the app reads them here and keeps no team rule."""
        self.teammate("maya", skills="plan-change, implement-change")
        self.teammate("ben")
        skills = {m["slug"]: m["skills"] for m in self.listed()["teammates"]}
        self.assertEqual(skills, {"ben": [], "maya": ["plan-change", "implement-change"]})

    def test_the_user_level_skills_are_listed_without_the_ones_a_hat_follows(self):
        """T508: the Skills group offers what the user installed that no hat follows, never a repository's own skill."""
        user = self.root / "user-skills"
        for name in ("hallmark", "plan-change", "raise-pr", "verify-change"):
            (user / name).mkdir(parents=True)
            (user / name / "SKILL.md").write_text("x")
        (user / "not-a-skill").mkdir()
        repo = self.root / "repo" / ".claude" / "skills" / "repo-only"
        repo.mkdir(parents=True)
        (repo / "SKILL.md").write_text("x")
        self.teammate("maya")
        with patch.object(hwlib, "USER_SKILLS", user):
            self.assertEqual(self.listed()["user_skills"], ["hallmark"])
        with patch.object(hwlib, "USER_SKILLS", self.root / "nowhere"):
            self.assertEqual(self.listed()["user_skills"], [])

    def test_the_list_names_the_word_for_all_roles(self):
        """T497: the app copies no team word, so the list says which word means every role."""
        self.teammate("maya")
        self.assertEqual(self.listed()["all_roles_word"], hwteam.ALL_ROLES)

    def test_no_team_folder_is_an_empty_list(self):
        self.assertEqual(
            self.listed(),
            {"teammates": [], "problems": [], "level_problems": [], "former": [], "roles": list(emp.hat_names()), "all_roles_word": hwteam.ALL_ROLES}
            | {"trait_names": list(hwvoice.TRAITS), "max_traits": hwvoice.MAX_TRAITS, "user_skills": []},  # T505; T508 (the test home holds no user-level skills)
        )
        self.assertFalse((self.profile / "team").exists())

    def test_a_level_the_runtime_refuses_is_listed_and_does_not_stop_the_list(self):
        """T496: the Settings page must open to correct the level, so the list names the problem instead of ending."""
        self.teammate("ben")
        (self.profile / "config" / "claude.json").write_text(json.dumps({"levels": {"mid": {"effort": "turbo"}}}))
        listed = self.listed()
        self.assertEqual(listed["teammates"][0]["level_effort"], "turbo")
        why = "'turbo' is not an effort of Claude Code: low, medium, high, xhigh, max"
        self.assertEqual(listed["level_problems"], [{"level": "mid", "key": "effort", "value": "turbo", "problem": why}])

    def test_the_list_is_the_same_with_team_mode_on_or_off(self):
        self.teammate("maya")
        on = self.listed()
        self.settings()
        self.assertEqual(self.listed(), on)
        self.assertEqual(len(on["teammates"]), 1)


class TeamCommandTests(TeamCase):
    def test_pick_shows_the_pick_and_changes_nothing(self):
        self.teammate("maya")
        self.teammate("ben")
        before = [self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("sessions", "events", "tasks")]
        files = sorted(p.name for p in (self.profile / "team").rglob("*"))
        said = self.team_command("pick", "T20", "build")
        self.assertRegex(said, r"T20 build: (ben|maya)")
        self.assertIn("longest idle", said)
        self.assertEqual([self.conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("sessions", "events", "tasks")], before)
        self.assertEqual(sorted(p.name for p in (self.profile / "team").rglob("*")), files)
        self.assertEqual(self.herdr_calls, [])

    def test_the_text_list_is_pinned_line_for_line(self):
        """T487: `team list --json` is added beside the text, which stays as it is: a line per teammate, then each bad file."""
        self.teammate("maya", seniority="senior", model="claude-sonnet-5-5", effort="high")
        self.teammate("ben", roles="build, qa", status="paused")
        (self.profile / "team" / "noname.md").write_text("---\ncolour: teal\nroles: all\n---\nHi\n")
        self.assertEqual(
            self.team_command("list").splitlines(),
            [
                "ben  Ben · mid · roles build, qa · paused · model default · effort default · this month no tokens counted",
                "maya  Maya · senior · all roles · active · model claude-sonnet-5-5 · effort high · this month no tokens counted",
                f"noname.md: not valid: {dict(hwteam.check_team(self.profile, 'claude'))['noname.md']}",
            ],
        )

    def test_list_shows_each_teammates_tokens_this_month(self):
        self.teammate("maya")
        this_month, last_month = self.z.now()[:7], "2020-01"
        ids = [self.open_session("maya", 30 + n, "build", "closed") for n in range(3)]
        for sid, month in zip(ids, (this_month, this_month, last_month)):
            self.conn.execute("UPDATE sessions SET created_at=? WHERE id=?", (f"{month}-05 09:00", sid))
        self.conn.commit()
        figures = {
            ids[0]: {"input": 1000, "output": 200, "cache_read": 0, "cache_write": 0},
            ids[1]: {"input": 3000, "output": 300, "cache_read": 0, "cache_write": 0},
            ids[2]: {"input": 900000, "output": 9, "cache_read": 0, "cache_write": 0},
        }
        with patch.object(self.z, "session_tokens", side_effect=lambda s: figures[s["id"]]):
            line = next(l for l in self.team_command("list").splitlines() if "Maya" in l)
        self.assertIn(self.z.fmt_usage({"input": 4000, "output": 500, "cache_read": 0, "cache_write": 0}), line)  # the two of this month


if __name__ == "__main__":
    unittest.main()
