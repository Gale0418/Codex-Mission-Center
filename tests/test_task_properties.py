"""用可重現的邊界值檢查 Markdown、HUD 投影與啟動鎖。"""
from itertools import product
import json
import os
from pathlib import Path
import random
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills/mission-center/scripts"))
from common.markdown_table import split_cells
import hud_autolaunch as hud
from mission_maintenance import run_handoff
from visual_state import normalize_tasks, select_visible_tasks


class TaskProperties(unittest.TestCase):
    def test_escaped_text_survives_compact_and_padded_rows(self):
        for length in range(7):
            for letters in product("界a\\|🦀", repeat=length):
                text = "".join(letters)
                packed = text.replace("\\", "\\\\").replace("|", "\\|")
                for row in (f"|A|{packed}|", f" | A | {packed} | "):
                    self.assertEqual(split_cells(row), ["A", text], row)
        for count in range(65):
            row = "|X|a" + "\\" * count
            if count % 2:
                with self.assertRaises(ValueError):
                    split_cells(row)
            self.assertEqual(split_cells(row + "|"), ["X", "a" + "\\" * (count // 2) + "|" * (count % 2)])

    def test_localized_headers_retain_ids(self):
        for labels in product(("識別碼", "ID"), ("標題", "Title"), ("狀態", "Status")):
            row = dict(zip(labels, ["A", "測試", "Ready"]))
            self.assertEqual(normalize_tasks([row]), [{"ID": "A", "Title": "測試", "Status": "Ready"}])

    def test_visible_slice_is_bounded_and_does_not_reorder_source(self):
        rng = random.Random(20261226)
        for n in range(80):
            tasks = [{"ID": i, "Status": rng.choice(("Done", "Ready", "Blocked", "Review"))} for i in range(n)]
            original = [row.copy() for row in tasks]
            for limit in (-1, 0, 1, 5, 9, 10, 11, 15, 42):
                active = [t for t in tasks if t["Status"] != "Done"][:max(0, min(limit, 10))]
                done = [t for t in tasks if t["Status"] == "Done"]
                remaining = max(0, limit - len(active))
                expected = active + done[max(0, len(done) - remaining):]
                self.assertEqual(select_visible_tasks(tasks, limit), expected, (n, limit))
                self.assertEqual(tasks, original)

    def test_disappearance_during_lock_observation_never_steals_or_drops_a_turn(self):
        for observation, owner in product((True, None), ("released", "replacement")):
            with self.subTest(observation=observation, owner=owner), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                path = hud.lock_path(root)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("starting", encoding="ascii")
                replacement = json.dumps({"pid": os.getpid(), "token": "other"})
                original = hud._existing_lock_state
                calls = []

                def observe(lock):
                    if calls:
                        return original(lock)
                    calls.append(lock)
                    if owner == "released":
                        lock.unlink()
                    else:
                        lock.write_text(replacement, encoding="ascii")
                    return observation

                with patch.object(hud, "_existing_lock_state", side_effect=observe), \
                     patch.object(hud, "_pid_alive", return_value=True), \
                     patch.object(hud, "_remove_stale_lock", return_value=False) as cleanup, \
                     patch.object(hud.time, "sleep"):
                    if owner == "released":
                        with hud.MetadataLock(root):
                            self.assertEqual(json.loads(path.read_text(encoding="ascii"))["pid"], os.getpid())
                        self.assertFalse(path.exists())
                    else:
                        with self.assertRaises(TimeoutError):
                            with hud.MetadataLock(root):
                                self.fail("acquired someone else's lock")
                        self.assertEqual(path.read_text(encoding="ascii"), replacement)
                    cleanup.assert_not_called()

    def test_lock_recovers_after_transient_incomplete_and_denied_reads(self):
        for attempts in (1, 2):
            for mode in ("empty", "denied"):
                with self.subTest(mode=mode, attempts=attempts), tempfile.TemporaryDirectory() as temp:
                    root = Path(temp)
                    path = hud.lock_path(root)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.touch()
                    waits = []

                    def release(_):
                        waits.append(1)
                        if len(waits) == attempts:
                            path.unlink()

                    original = Path.open

                    def opening(p, *args, **kwargs):
                        if mode == "denied" and p == path and len(waits) < attempts:
                            raise PermissionError("sharing violation")
                        return original(p, *args, **kwargs)

                    with patch.object(hud.time, "sleep", side_effect=release), patch.object(Path, "open", opening):
                        with hud.MetadataLock(root):
                            self.assertEqual(len(waits), attempts)
                        self.assertFalse(path.exists())


class HandoffProperties(unittest.TestCase):
    def test_only_live_tasks_offer_a_next_action_and_history_is_preserved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            target = root / "MissionCenter"
            target.mkdir()
            ledger = target / "execution-ledger.jsonl"
            pulses = [dict(schemaVersion="1.0", kind="execution-pulse", pulseId=f"p{i}",
                           taskId="T1", phase="verify", outcome='確認"紀錄' * 5,
                           nextAction="續做", evidenceRef="tests", budgetRemaining=i,
                           causalParent=f"p{i - 1}" if i else None, recordedAt="2026-01-01T00:00:00Z")
                      for i in range(40)]
            original = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in pulses).encode()
            ledger.write_bytes(original)
            tasks = target / "tasks.md"
            for status in ("Ready", "Review", "Done", "In Progress", "Blocked", "Backlog"):
                tasks.write_text(f"| ID | Title | Status |\n| --- | --- | --- |\n| T1 | 測試 | {status} |\n",
                                 encoding="utf-8")
                action = None if status == "Done" else "續做"
                lengths = []
                for limit in (0, 1024, 1536, 2048, 4096, 8192):
                    result = run_handoff(root, "t1" if limit % 3 else None, limit)
                    self.assertEqual(result["executionOnly"], action is not None)
                    self.assertEqual(result["executionNextAction"], action)
                    self.assertEqual(result["nextAction"], action)
                    self.assertEqual(result["latestPulse"]["nextAction"], "續做")
                    history = result["causalChain"]
                    self.assertEqual(history, pulses[len(pulses) - len(history):])
                    lengths.append(len(history))
                    content = (result["content"] or "").encode()
                    self.assertEqual(len(content), result["bytes"])
                    self.assertLessEqual(len(content), limit)
                self.assertEqual(lengths, sorted(lengths))
                self.assertGreater(lengths[-1], 0)
            self.assertEqual(ledger.read_bytes(), original)

            # Each back edge, self-edge or missing parent must stop the read.
            for i in range(8):
                for parent in (f"p{i}", f"p{i+1}", "missing"):
                    invalid = pulses[:10]
                    invalid[i] = dict(invalid[i], causalParent=parent)
                    ledger.write_text("".join(json.dumps(row) + "\n" for row in invalid), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        run_handoff(root)


if __name__ == "__main__":
    unittest.main()
