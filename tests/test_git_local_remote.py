"""Test concurrent Git updates using a temporary local bare repository."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which('git'), 'Git is required')
class LocalRemoteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.remote = self.root / 'local origin.git'
        self.env = {key: value for key, value in os.environ.items()
                    if not key.startswith('GIT_')}
        self.env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull,
                        GIT_ALLOW_PROTOCOL='file', LC_ALL='C')
        self.git(self.root, 'init', '--bare', '-b', 'main', str(self.remote))
        self.first = self.root / 'first clone'
        self.second = self.root / 'second clone'
        self.clone(self.first)
        self.commit(self.first, 'base.txt', 'base')
        self.git(self.first, 'push', 'origin', 'main')
        self.clone(self.second)

    def run_git(self, cwd, *args, check=True):
        return subprocess.run(
            ['git', '-c', f'core.hooksPath={self.root / "no-hooks"}', *args],
            cwd=cwd, env=self.env, check=check, capture_output=True,
            text=True, timeout=30,
        )

    def git(self, cwd, *args):
        return self.run_git(cwd, *args).stdout.strip()

    def clone(self, target):
        self.git(self.root, 'clone', str(self.remote), str(target))
        self.git(target, 'config', 'user.name', 'Local Remote Test')
        self.git(target, 'config', 'user.email', 'sandbox@example.invalid')
        self.git(target, 'config', 'commit.gpgsign', 'false')
        self.git(target, 'config', 'core.autocrlf', 'false')

    def commit(self, clone, filename, value):
        (clone / filename).write_bytes((value + '\n').encode('utf-8'))
        self.git(clone, 'add', '--', filename)
        self.git(clone, 'commit', '-m', f'Add {filename}')
        return self.git(clone, 'rev-parse', 'HEAD')

    def test_stale_push_preserves_remote_then_merge_preserves_both_commits(self):
        first = self.commit(self.first, 'first.txt', 'first')
        second = self.commit(self.second, 'second.txt', 'second')
        self.git(self.first, 'push', 'origin', 'main')

        rejected = self.run_git(
            self.second, 'push', '--porcelain', 'origin', 'main', check=False,
        )
        self.assertNotEqual(rejected.returncode, 0)
        expected_statuses = {
            '!\trefs/heads/main:refs/heads/main\t[rejected] (fetch first)',
            '!\trefs/heads/main:refs/heads/main\t[rejected] (non-fast-forward)',
        }
        self.assertTrue(expected_statuses.intersection(rejected.stdout.splitlines()),
                        f'Unexpected push failure:\n{rejected.stdout}\n{rejected.stderr}')
        self.assertEqual(self.git(self.remote, 'rev-parse', 'refs/heads/main'), first)
        self.assertEqual(self.git(self.second, 'rev-parse', 'HEAD'), second)

        self.git(self.second, 'fetch', 'origin')
        self.assertEqual(self.git(self.second, 'rev-parse', 'origin/main'), first)
        self.git(self.second, 'merge', '--no-edit', 'origin/main')
        merge = self.git(self.second, 'rev-parse', 'HEAD')
        parents = self.git(self.second, 'rev-list', '--parents', '-n', '1', merge)
        self.assertEqual(parents.split()[1:], [second, first])
        self.git(self.second, 'push', 'origin', 'main')

        self.assertEqual(self.git(self.remote, 'rev-parse', 'refs/heads/main'), merge)
        self.assertEqual(self.git(self.remote, 'show', 'main:first.txt'), 'first')
        self.assertEqual(self.git(self.remote, 'show', 'main:second.txt'), 'second')
        self.assertEqual(self.git(self.second, 'status', '--porcelain'), '')


if __name__ == '__main__':
    unittest.main()
