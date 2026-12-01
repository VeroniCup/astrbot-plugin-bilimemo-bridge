import unittest
from datetime import datetime

from bridge_core import candidate_from_memory, choose_candidates


NOW = datetime(2026, 11, 25, 17, 0)
BASE = {
    "rpid": "proactive_watch_1",
    "user_id": "self",
    "source": "bilibili",
    "memory_type": "video",
    "time": "2026-11-25 15:35",
    "text": "[2026-11-25 15:35] 机器人看了视频《英国乡村Vlog》(UP主: Naaana) 评分:7.5/10 心情:平静 理由:优美 感想:很喜欢安静的小镇街道和阳光 内容:乡村风光",
}


class BridgeCoreTests(unittest.TestCase):
    def test_accepts_scored_self_video(self):
        x = candidate_from_memory(BASE, owner_umo="qq:FriendMessage:abc", now=NOW)
        self.assertEqual(x.score, 7.5)
        self.assertIn("英国乡村Vlog", x.content)
        self.assertIn("不应直接推断为长期稳定喜好", x.content)

    def test_preserves_nested_book_quotes_in_video_title(self):
        title = "让 AI 体验《囚徒困境》会怎样？"
        record = {**BASE, "text": BASE["text"].replace("英国乡村Vlog", title)}
        entry = candidate_from_memory(record, owner_umo="xx", now=NOW)
        self.assertEqual(entry.title, title)
        self.assertIn(title, entry.content)

    def test_missing_mood_is_not_invented(self):
        record = {**BASE, "text": BASE["text"].replace("心情:平静 ", "")}
        entry = candidate_from_memory(record, owner_umo="xx", now=NOW)
        self.assertEqual(entry.mood, "未记录")

    def test_filters_out_low_score_and_non_video_and_private(self):
        low = {**BASE, "text": BASE["text"].replace("7.5/10", "5/10")}
        self.assertIsNone(candidate_from_memory(low, owner_umo="xx", now=NOW))
        self.assertIsNone(candidate_from_memory({**BASE, "memory_type": "chat"}, owner_umo="xx", now=NOW))
        self.assertIsNone(candidate_from_memory({**BASE, "user_id": "someone"}, owner_umo="xx", now=NOW))
        self.assertIsNone(candidate_from_memory({**BASE, "text": BASE["text"] + " API Key: secret"}, owner_umo="xx", now=NOW))

    def test_stale_records_ignored(self):
        old = {**BASE, "time": "2026-11-10 00:00"}
        self.assertIsNone(candidate_from_memory(old, owner_umo="xx", now=NOW))

    def test_deduplicates_same_title_same_day_and_scopes_owner(self):
        same = {**BASE, "rpid": "new_rpid", "time": "2026-11-25 16:00"}
        items = choose_candidates([BASE, same], owner_umo="qq:FriendMessage:abc",
                                  min_score=7, lookback_hours=168, now=NOW)
        self.assertEqual(len(items), 1)
        diff = candidate_from_memory(BASE, owner_umo="qq:FriendMessage:other", now=NOW)
        self.assertNotEqual(items[0].key, diff.key)

    def test_no_genuine_review_no_record(self):
        no_review = {**BASE, "text": BASE["text"].replace("很喜欢安静的小镇街道和阳光", "好")}
        self.assertIsNone(candidate_from_memory(no_review, owner_umo="xx", now=NOW))


if __name__ == "__main__":
    unittest.main()
