"""Privacy boundaries specific to the shareable source edition; no live APIs."""
from contextlib import contextmanager
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / 'Runtime/src'
sys.path.insert(0, str(SOURCE))
sys.path.insert(0, str(SOURCE / 'vendor/wechat-auto-reply'))

from profile_scope import facts_for_message, owner_name_reply, owner_profile, reply_in_scope
from zhiliao_local_paths import data_dir, import_profile


class PublicPrivacyTests(unittest.TestCase):
    def test_missing_profile_never_invents_name_or_biography(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = str(Path(directory) / 'missing.json')
            with patch.dict('os.environ', {'ZHILIAO_OWNER_PROFILE': missing}):
                self.assertEqual(owner_profile(), {})
                self.assertIsNone(owner_name_reply('你叫什么'))
                self.assertIn('向本人核实', facts_for_message('你叫什么'))

    def test_optional_profile_is_scoped_to_current_question(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'profile.json'
            path.write_text(json.dumps({'name': '阿辰', 'alias': '小辰', 'school': '虚构学院'}))
            with patch.dict('os.environ', {'ZHILIAO_OWNER_PROFILE': str(path)}):
                self.assertEqual(owner_name_reply('你叫什么'), '我叫阿辰 叫我小辰就行')
                self.assertNotIn('虚构学院', facts_for_message('你叫什么'))
                self.assertIn('虚构学院', facts_for_message('你在哪个学校'))
                self.assertFalse(reply_in_scope('你叫什么', '我在虚构学院上学'))

    def test_profile_rejects_symlink_and_unrecognized_schema(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'profile.json'
            path.write_text('{"unexpected":"value"}')
            with patch.dict('os.environ', {'ZHILIAO_OWNER_PROFILE': str(path)}):
                self.assertEqual(owner_profile(), {})
            link = Path(directory) / 'linked.json'
            link.symlink_to(path)
            with patch.dict('os.environ', {'ZHILIAO_OWNER_PROFILE': str(link)}):
                self.assertEqual(owner_profile(), {})

    def test_public_state_is_separate_and_legacy_import_requires_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            old = home / 'Library/Application Support/Zhiliao-R8-Native'
            old.mkdir(parents=True)
            (old / 'native-profile.json').write_text('{}')
            with patch.dict('os.environ', {'ZHILIAO_IMPORT_LEGACY_PROFILE': '0'}):
                self.assertEqual(import_profile(home)['code'], 'legacy_import_disabled')
            self.assertFalse(data_dir(home).exists())
            self.assertEqual(data_dir(home).name, 'Zhiliao-Public-Local')


if __name__ == '__main__':
    unittest.main()
