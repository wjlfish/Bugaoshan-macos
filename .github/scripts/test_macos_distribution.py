import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parent))
import macos_signing
import macos_dmg

class PersonalDistributionTest(unittest.TestCase):
    def test_build_order_across_channels_and_versions(self):
        cases = [
            ('v2.5.4-preview', '205040000'),
            ('v2.5.4-preview.31', '205040031'),
            ('v2.5.4-preview.34', '205040034'),
            ('v2.5.4-preview.36', '205040036'),
            ('v2.5.4-preview.4999', '205044999'),
            ('v2.5.4-rc', '205045000'),
            ('v2.5.4-rc1', '205045001'),
            ('v2.5.4-rc4998', '205049998'),
            ('v2.5.4', '205049999'),
            ('v2.5.5-preview', '205050000'),
            ('v2.6.0', '206009999'),
            ('v3.0.0-preview', '300000000'),
        ]
        previous = 20513
        for tag, expected in cases:
            with self.subTest(tag=tag):
                version, build = macos_dmg.distribution_version(tag)
                self.assertEqual(version, tag[1:].partition('-')[0])
                self.assertEqual(build, expected)
                self.assertGreater(int(build), previous)
                previous = int(build)

    def test_reject_invalid_or_colliding_dmg_versions(self):
        for tag in ('v2.5', 'v2.05.4', 'v2.100.0', 'v2.5.100', 'v２.5.4',
                    'v2.5.4-beta', 'v2.5.4-preview.0', 'v2.5.4-preview.02',
                    'v2.5.4-preview.5000', 'v2.5.4-rc0', 'v2.5.4-rc4999',
                    'v2.5.4-rc1\n', 'v2.5.4+20504', 'v22.0.0'):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                macos_dmg.distribution_version(tag)

    def test_sign_defaults_to_tag_and_rejects_stale_version_pair(self):
        command = ['macos_dmg.py', 'sign', '--tag', 'v2.5.4-preview.36',
                   '--sha', 'a' * 40, '--output', 'signed']
        for extra in ([], ['--version', '2.5.4', '--build', '205040036']):
            with patch.object(macos_dmg, 'sign') as sign, patch.object(sys, 'argv', command + extra):
                macos_dmg.main()
                args = sign.call_args.args[0]
                self.assertEqual((args.version, args.build), ('2.5.4', '205040036'))
        for extra in (['--version', '2.5.4'], ['--version', '2.5.4', '--build', '20513']):
            with patch.object(macos_dmg, 'sign') as sign, patch.object(sys, 'argv', command + extra):
                with self.assertRaises(ValueError):
                    macos_dmg.main()
                sign.assert_not_called()

    def test_staple_and_validate_retry_transient_disconnect(self):
        for action in ['staple', 'validate']:
            with self.subTest(action=action), patch.object(macos_dmg, 'run', side_effect=[RuntimeError('-1005'), 'ok']) as run, patch.object(macos_dmg.time, 'sleep'):
                self.assertEqual(macos_dmg.stapler(action, Path('test.dmg')), 'ok')
                self.assertEqual(run.call_count, 2)
                self.assertEqual(run.call_args.args[:3], ('xcrun', 'stapler', action))
    def test_final_validation_failure_is_not_ignored(self):
        with patch.object(macos_dmg, 'run', side_effect=RuntimeError('invalid')) as run, patch.object(macos_dmg.time, 'sleep'):
            with self.assertRaises(RuntimeError):
                macos_dmg.stapler('validate', Path('test.app'))
            self.assertEqual(run.call_count, 3)
    def test_select_does_not_require_an_upstream_signing_marker(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)
            def git(*args):
                return subprocess.check_output(['git', *args], cwd=source, text=True).strip()
            git('init', '-q')
            git('config', 'user.name', 'Test')
            git('config', 'user.email', 'test@example.invalid')
            (source/'pubspec.yaml').write_text('version: 2.5.3+20503\n')
            git('add', '.')
            git('commit', '-qm', 'source without signing config')
            git('tag', 'v2.5.4-preview.31')
            git('update-ref', 'refs/remotes/origin/preview', 'HEAD')
            actual=macos_signing.run
            def missing_release(*args, **kwargs):
                if args[0]=='gh':
                    return subprocess.CompletedProcess(args, 1, '', 'release not found')
                return actual(*args, **kwargs)
            with patch.object(macos_signing, 'run', side_effect=missing_release):
                selected=macos_signing.select(source)
            self.assertEqual(selected['ready'], 'true')
            self.assertEqual(selected['sha'], git('rev-parse','HEAD'))
            self.assertEqual(selected['version'], '2.5.4')
            self.assertEqual(selected['build'], '205040031')
    def test_published_release_is_skipped(self):
        with patch.object(macos_signing, 'git', return_value='v2.5.4'), patch.object(macos_signing, 'run', return_value=subprocess.CompletedProcess([],0,'{"isDraft":false}','')):
            self.assertEqual(macos_signing.select(Path('source')), {'ready':'false'})
if __name__=='__main__':
    unittest.main()
