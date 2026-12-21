"""A teammate's voice and face (T505): `bin/hw team propose|add|edit` take voice traits (checkboxes, eight of them), a face
number and the user's own picture; `bin/lib/hwvoice.py` makes the voice card from the traits and `bin/lib/hwface.py` holds the
picture. Existing teammates and a teammate added with none of these are written exactly as before."""

import json
import struct
import zlib

import _load  # noqa: F401  (puts bin/lib on sys.path)

import hwteam
import hwvoice
from test_hw_team_hiring import HiringCase

ADD = ("add", "--name", "Kai", "--colour", "#2f9e8f", "--seniority", "mid", "--roles", "all")


def png(width=256, height=256, padding=0):
    """A real PNG of one flat colour; `padding` bytes of a text chunk make it bigger."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    rows = b"".join(b"\x00" + b"\x20\x80\xa0" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"tEXt", b"x\x00" + b"a" * padding)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


class VoiceCase(HiringCase):
    def card(self, slug):
        return next(m for m in hwteam.read_team(self.profile) if m.slug == slug).voice_card

    def rules(self, slug):
        return hwteam.rules_block(next(m for m in hwteam.read_team(self.profile) if m.slug == slug))

    def picture(self, **kwargs):
        path = self.profile / "picked.png"
        path.write_bytes(png(**kwargs))
        return str(path)

    def folder_names(self):
        return sorted(p.name for p in self.team_dir.iterdir()) if self.team_dir.exists() else []


class ProposalTests(VoiceCase):
    def propose(self, *args):
        return json.loads(self.team_command("propose", "--json", *args))

    def test_two_traits_the_fewest_teammates_hold_and_a_face_nobody_holds(self):
        self.teammate("maya", traits="warm, direct", face="3")
        proposal = self.propose()
        self.assertEqual(proposal["traits"], ["dry", "concise"])  # least held first, the list's order on ties
        self.assertEqual(proposal["face"], 6)  # the first block of six faces that holds none of the team's
        self.assertEqual({"name", "slug", "colour", "traits", "face"}, set(proposal))

    def test_a_team_with_none_gets_the_first_two_and_the_first_face(self):
        proposal = self.propose()
        self.assertEqual((proposal["traits"], proposal["face"]), (["warm", "dry"], 0))

    def test_a_proposal_writes_nothing(self):
        self.teammate("maya")
        before = self.tree()
        self.propose()
        self.assertEqual(self.tree(), before)


class AddWithTraitsTests(VoiceCase):
    def test_traits_become_the_header_and_a_card_the_rules_hold(self):
        self.team_command(*ADD, "--traits", "direct,concise")
        text = (self.team_dir / "kai.md").read_text()
        self.assertIn("traits: direct, concise\n", text)
        self.assertEqual(self.card("kai"), hwvoice.voice_card(["direct", "concise"]))
        self.assertEqual(
            self.card("kai"),
            "Your voice, in chat lines and summaries only (never in code, plans or findings):\n"
            "- Direct: you say the point first and plainly.\n"
            "- Concise: the fewest words that say it; one short line where one will do.",
        )
        self.assertIn("never in code, plans or findings", self.rules("kai"))
        self.assertIn("- Concise:", self.rules("kai"))
        [kai] = self.listed()["teammates"]
        self.assertEqual(kai["traits"], ["direct", "concise"])

    def test_an_empty_card_keeps_todays_rules_block(self):
        self.team_command(*ADD)
        self.assertEqual(self.card("kai"), "")
        self.assertEqual(self.rules("kai"), "# You are Kai\n\n")
        self.assertEqual((self.team_dir / "kai.md").read_text().count("\n"), 7)  # the header only, as before
        [kai] = self.listed()["teammates"]
        self.assertEqual((kai["traits"], kai["face"], kai["face_file"]), ([], None, None))


class TraitCheckTests(VoiceCase):
    def test_traits_and_face_are_the_only_new_header_keys(self):
        """Any key but the old eight, `traits` and `face` is still refused by the reader."""
        self.team_dir.mkdir(parents=True)
        (self.team_dir / "maya.md").write_text("---\nname: Maya\nroles: all\ntraits: warm\nface: 4\n---\nHi\n")
        (self.team_dir / "ben.md").write_text("---\nname: Ben\nroles: all\nvoice: warm\n---\nHi\n")
        problems = dict(hwteam.check_team(self.profile, "claude"))
        self.assertNotIn("maya.md", problems)
        self.assertIn("voice", problems["ben.md"])

    def test_a_bad_trait_or_face_in_a_file_is_a_problem_of_that_file(self):
        self.team_dir.mkdir(parents=True)
        for slug, extra in (("a", "traits: moody"), ("b", "traits: warm, dry, direct, concise"), ("c", "face: -1"), ("d", "face: one"), ("e", "face: 1000000")):
            (self.team_dir / f"{slug}.md").write_text(f"---\nname: Name{slug}\nroles: all\n{extra}\n---\nHi\n")
        self.assertEqual(sorted(dict(hwteam.check_team(self.profile, "claude"))), ["a.md", "b.md", "c.md", "d.md", "e.md"])

    def test_a_bad_trait_is_refused_with_the_traits_there_are_and_nothing_changes(self):
        self.teammate("maya", voice="", traits="warm", face="1")
        for words, args in (
            ("warm, dry, direct", ("--traits", "moody")),
            ("at most three", ("--traits", "warm,dry,direct,concise")),
            ("one line", ("--traits", "warm\nface: 5")),
            ("one line", ("--traits", "warm\rface: 5")),
            ("warm, dry, direct", ("--traits", "")),
        ):
            self.assertIn(words, self.refusal(*ADD, *args), args)
            self.assertIn(words, self.refusal("edit", "maya", *args), args)

    def test_a_repeated_trait_counts_once(self):
        self.team_command(*ADD, "--traits", "warm,warm,dry,direct")
        self.assertEqual(self.listed()["teammates"][0]["traits"], ["warm", "dry", "direct"])


class EditTraitsTests(VoiceCase):
    def test_new_traits_replace_the_header_and_card_whole_and_nothing_else(self):
        self.team_command(*ADD, "--traits", "direct", "--model", "claude-opus-5-5")
        self.memory("kai")
        before = (self.team_dir / "kai.md").read_text().splitlines()
        self.team_command("edit", "kai", "--traits", "warm,curious")
        after = (self.team_dir / "kai.md").read_text()
        self.assertEqual(self.card("kai"), hwvoice.voice_card(["warm", "curious"]))
        self.assertEqual(hwteam.split_file(after)[0]["traits"], "warm, curious")
        changed = [line for line in after.splitlines() if line not in before]
        self.assertEqual(changed[0], "traits: warm, curious")
        self.assertEqual(hwteam.split_file(after)[0]["model"], "claude-opus-5-5")
        self.assertNotIn("Direct:", after)

    def test_clearing_traits_leaves_no_traits_line_and_an_empty_card(self):
        self.team_command(*ADD, "--traits", "direct")
        self.team_command("edit", "kai", "--clear", "traits")
        self.assertNotIn("traits", self.header("kai"))
        self.assertEqual(self.card("kai"), "")
        self.assertEqual(self.listed()["teammates"][0]["traits"], [])

    def test_traits_on_a_file_with_an_empty_card_and_no_traits_are_allowed(self):
        self.teammate("maya", voice="")
        self.team_command("edit", "maya", "--traits", "dry")
        self.assertEqual(self.card("maya"), hwvoice.voice_card(["dry"]))


class HandWrittenCardTests(VoiceCase):
    def test_traits_are_refused_for_a_card_written_by_hand_and_the_file_is_unchanged(self):
        self.teammate("maya", voice="You are warm.\nYou never pad.")
        said = self.refusal("edit", "maya", "--traits", "warm")
        self.assertIn("by hand", said)
        self.assertIn("by hand", self.refusal("edit", "maya", "--clear", "traits"))

    def test_an_edit_of_her_colour_keeps_the_card(self):
        self.teammate("maya", voice="You are warm.\nYou never pad.")
        before = (self.team_dir / "maya.md").read_text()
        self.team_command("edit", "maya", "--colour", "#7a5af8")
        self.assertEqual((self.team_dir / "maya.md").read_text(), before.replace("colour: teal", "colour: #7a5af8"))
        self.assertEqual(self.card("maya"), "You are warm.\nYou never pad.")


class FaceNumberTests(VoiceCase):
    def test_a_face_number_is_written_changed_listed_and_cleared(self):
        self.team_command(*ADD, "--face", "17")
        self.assertEqual(self.header("kai")["face"], "17")
        self.assertEqual(self.listed()["teammates"][0]["face"], 17)
        self.team_command("edit", "kai", "--face", "18")
        self.assertEqual(self.header("kai")["face"], "18")
        self.team_command("edit", "kai", "--clear", "face")
        self.assertNotIn("face", self.header("kai"))
        self.assertIsNone(self.listed()["teammates"][0]["face"])

    def test_a_bad_number_is_refused_in_one_sentence_and_nothing_changes(self):
        self.teammate("maya")
        for value in ("-1", "one", "1.5", "1000000", "", "7\nname: Evil"):
            self.assertIn("face", self.refusal(*ADD, "--face", value), value)
            self.assertIn("face", self.refusal("edit", "maya", "--face", value), value)


class UploadedFaceTests(VoiceCase):
    def test_a_picture_is_kept_in_her_memory_folder_and_listed(self):
        picked = self.picture()
        self.team_command(*ADD, "--face-image", picked)
        kept = self.team_dir / "kai" / "face.png"
        self.assertEqual(kept.read_bytes(), png())
        self.assertEqual(self.listed()["teammates"][0]["face_file"], str(kept))
        self.team_command("edit", "kai", "--face-image", self.picture(width=300, height=300))
        self.assertEqual(kept.read_bytes(), png(300, 300))
        self.team_command("edit", "kai", "--clear", "face-image")
        self.assertFalse(kept.exists())
        self.assertIsNone(self.listed()["teammates"][0]["face_file"])

    def test_a_picture_for_a_hand_made_teammate_makes_her_memory_folder(self):
        self.teammate("maya")
        (self.team_dir / "maya").rmdir()
        self.team_command("edit", "maya", "--face-image", self.picture())
        self.assertTrue((self.team_dir / "maya" / "face.png").is_file())

    def test_the_picture_does_not_touch_her_memory(self):
        self.team_command(*ADD)
        self.memory("kai")
        before = (self.team_dir / "kai" / "learnings.md").read_bytes()
        self.team_command("edit", "kai", "--face-image", self.picture())
        self.assertEqual((self.team_dir / "kai" / "learnings.md").read_bytes(), before)


class UploadedFaceRefusalTests(VoiceCase):
    def bad_files(self):
        notpng = self.profile / "notpng.png"
        notpng.write_bytes(b"GIF89a" + b"\x00" * 100)
        svg = self.profile / "face.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>')
        big = self.profile / "big.png"
        big.write_bytes(png(padding=310 * 1024))
        wide, huge = self.profile / "wide.png", self.profile / "huge.png"
        wide.write_bytes(png(width=200, height=100))
        huge.write_bytes(png(width=513, height=513))
        return {
            "not a PNG": notpng,
            "not a PNG ": svg,
            "300 KB": big,
            "square": wide,
            "512": huge,
            "no file": self.profile / "missing.png",
        }

    def test_each_refusal_is_one_sentence_and_an_add_leaves_nothing_behind(self):
        for words, path in self.bad_files().items():
            said = self.refusal(*ADD, "--face-image", str(path))
            self.assertIn(words.strip() if words != "no file" else "missing.png", said, words)
        self.assertEqual(self.folder_names(), [])

    def test_a_refused_edit_keeps_the_old_picture(self):
        self.team_command(*ADD, "--face-image", self.picture())
        for path in self.bad_files().values():
            self.refusal("edit", "kai", "--face-image", str(path))
        self.assertEqual((self.team_dir / "kai" / "face.png").read_bytes(), png())

    def test_the_picture_goes_with_her_into_the_archive_and_back(self):
        self.team_command(*ADD, "--face-image", self.picture())
        self.team_command("remove", "kai")
        self.assertEqual((self.team_dir / ".archive" / "kai" / "face.png").read_bytes(), png())
        self.team_command("rehire", "kai")
        self.assertEqual((self.team_dir / "kai" / "face.png").read_bytes(), png())
        self.assertEqual(self.listed()["teammates"][0]["face_file"], str(self.team_dir / "kai" / "face.png"))


class ListTests(VoiceCase):
    def test_the_list_names_the_traits_to_offer_and_says_whose_card_is_by_hand(self):
        """The dialog offers what `bin/hw` gives: the eight traits and how many may be ticked; a card with no traits is hers by hand."""
        self.teammate("maya", voice="You are warm.")
        self.team_command(*ADD, "--traits", "dry")
        self.teammate("ben", voice="")
        listed = self.listed()
        self.assertEqual(listed["trait_names"], list(hwvoice.TRAITS))
        self.assertEqual(listed["max_traits"], 3)
        self.assertEqual({m["slug"]: m["card_by_hand"] for m in listed["teammates"]}, {"ben": False, "kai": False, "maya": True})
