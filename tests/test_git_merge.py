"""Offline smoke test for creating a branch, committing, and merging in Git."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which('git'), 'Git must be installed')
class GitMergeSmokeTest(unittest.TestCase):
    def test_feature_merge_preserves_content_and_both_parents(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)

            env = {key: value for key, value in os.environ.items()
                   if not key.startswith('GIT_')}
            env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)

            def git(*args):
                return subprocess.run(
                    ['git', *args], cwd=root, env=env, check=True,
                    capture_output=True, text=True, timeout=30,
                ).stdout.strip()

            git('init', '-b', 'main')
            git('config', 'user.name', 'Git Workflow Test')
            git('config', 'user.email', 'test@example.invalid')
            git('config', 'commit.gpgsign', 'false')
            git('config', 'core.autocrlf', 'false')
            git('config', 'core.hooksPath', str(root / '.git' / 'no-hooks'))
            (root / 'base.txt').write_text('base\n', encoding='utf-8')
            git('add', 'base.txt')
            git('commit', '-m', 'Initialize test repository')
            base = git('rev-parse', 'HEAD')

            git('switch', '-c', 'feature/example')
            (root / 'feature.txt').write_text('feature\n', encoding='utf-8')
            git('add', 'feature.txt')
            git('commit', '-m', 'Add feature fixture')
            feature = git('rev-parse', 'HEAD')

            git('switch', 'main')
            git('merge', '--no-ff', '--no-edit', 'feature/example')
            parents = git('rev-list', '--parents', '-n', '1', 'HEAD').split()[1:]
            self.assertEqual(parents, [base, feature])
            self.assertEqual((root / 'feature.txt').read_text(encoding='utf-8'), 'feature\n')
            self.assertEqual((root / 'base.txt').read_text(encoding='utf-8'), 'base\n')
            self.assertEqual(git('status', '--porcelain'), '')


if __name__ == '__main__':
    unittest.main()
