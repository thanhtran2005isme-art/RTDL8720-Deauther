"""Regression tests for Git worktree and index recovery (offline)."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which('git'), 'Git is required')
class WorktreeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'main'
        self.root.mkdir()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        self.git('init', '-b', 'main')
        self.git('config', 'user.name', 'Sandbox Test')
        self.git('config', 'user.email', 'sandbox@example.invalid')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('config', 'core.autocrlf', 'false')
        self.git('config', 'core.hooksPath', str(self.root / '.git' / 'no-hooks'))
        self.file = self.root / 'tracked.txt'
        self.file.write_bytes(b'base\n')
        self.git('add', 'tracked.txt')
        self.git('commit', '-m', 'Baseline')
        self.base = self.git('rev-parse', 'HEAD')

    def git(self, *args):
        return subprocess.run(['git', *args], cwd=self.root, env=self.env,
                              check=True, capture_output=True, text=True,
                              timeout=15).stdout.strip()

    def test_linked_worktree_has_independent_index_and_shared_branch_refs(self):
        linked = self.root.parent / 'linked tree'
        self.git('worktree', 'add', '-b', 'feature/linked', str(linked))
        (linked / 'tracked.txt').write_bytes(b'linked change\n')
        self.git('-C', str(linked), 'add', '--', 'tracked.txt')

        self.assertEqual(self.git('diff', '--cached', '--name-only'), '')
        self.assertEqual(self.file.read_bytes(), b'base\n')
        self.assertEqual(self.git('-C', str(linked), 'show', ':tracked.txt'), 'linked change')
        self.git('-C', str(linked), 'commit', '-m', 'Commit in linked worktree')
        feature = self.git('-C', str(linked), 'rev-parse', 'HEAD')
        self.assertEqual(self.git('rev-parse', 'refs/heads/feature/linked'), feature)
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.base)

        self.git('worktree', 'remove', str(linked))
        self.assertFalse(linked.exists())
        self.assertEqual(self.git('rev-parse', 'refs/heads/feature/linked'), feature)
        self.assertEqual(sum(line.startswith('worktree ') for line in
                             self.git('worktree', 'list', '--porcelain').splitlines()), 1)

    def test_linked_worktree_rejects_removal_with_untracked_file(self):
        linked = self.root.parent / 'linked tree'
        self.git('worktree', 'add', '--detach', str(linked))
        local_file = linked / 'unsaved.txt'
        local_file.write_bytes(b'untracked\n')

        with self.assertRaises(subprocess.CalledProcessError):
            self.git('worktree', 'remove', str(linked))
        self.assertEqual(local_file.read_bytes(), b'untracked\n')
        self.assertEqual(self.git('-C', str(linked), 'rev-parse', 'HEAD'), self.base)
        self.assertEqual(sum(line.startswith('worktree ') for line in
                             self.git('worktree', 'list', '--porcelain').splitlines()), 2)

        local_file.unlink()
        self.git('worktree', 'remove', str(linked))
        self.assertFalse(linked.exists())
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_restore_staged_keeps_worktree(self):
        self.file.write_bytes(b'edited\n')
        self.git('add', 'tracked.txt')
        self.git('restore', '--staged', '--', 'tracked.txt')
        self.assertEqual(self.git('diff', '--cached', '--name-only'), '')
        self.assertEqual(self.git('diff', '--name-only'), 'tracked.txt')
        self.assertEqual(self.file.read_bytes(), b'edited\n')

    def test_restore_worktree_preserves_index(self):
        self.file.write_bytes(b'staged\n')
        self.git('add', 'tracked.txt')
        self.file.write_bytes(b'unstaged\n')
        self.git('restore', '--', 'tracked.txt')
        self.assertEqual(self.file.read_bytes(), b'staged\n')
        self.assertEqual(self.git('diff', '--name-only'), '')
        self.assertEqual(self.git('diff', '--cached', '--name-only'), 'tracked.txt')

    def test_stash_round_trip_preserves_untracked_and_index(self):
        self.file.write_bytes(b'staged\n')
        self.git('add', 'tracked.txt')
        self.file.write_bytes(b'working\n')
        extra = self.root / 'extra.txt'
        extra.write_bytes(b'extra\n')
        self.git('stash', 'push', '--include-untracked', '-m', 'Fixture')
        self.assertEqual(self.git('status', '--porcelain'), '')
        self.assertFalse(extra.exists())
        self.git('stash', 'pop', '--index')
        self.assertEqual(self.file.read_bytes(), b'working\n')
        self.assertEqual(self.git('show', ':tracked.txt'), 'staged')
        self.assertEqual(extra.read_bytes(), b'extra\n')
        self.assertEqual(self.git('stash', 'list'), '')

    def test_soft_reset_retains_staged_change(self):
        self.file.write_bytes(b'committed\n')
        self.git('add', 'tracked.txt')
        self.git('commit', '-m', 'Edit fixture')
        self.git('reset', '--soft', self.base)
        self.assertEqual(self.git('rev-parse', 'HEAD'), self.base)
        self.assertEqual(self.git('diff', '--cached', '--name-only'), 'tracked.txt')
        self.assertEqual(self.file.read_bytes(), b'committed\n')


if __name__ == '__main__':
    unittest.main()
