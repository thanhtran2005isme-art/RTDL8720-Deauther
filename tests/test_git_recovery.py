"""Offline regression tests for Git conflict handling and recovery."""

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


@unittest.skipUnless(shutil.which('git'), 'Git must be installed')
class GitRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
        self.env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
        self.git('init', '-b', 'main')
        self.git('config', 'user.name', 'Git Workflow Test')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('config', 'core.autocrlf', 'false')
        self.git('config', 'core.hooksPath', str(self.root / '.git' / 'no-hooks'))
        self.base = self.commit_file('base.txt', 'base', 'Initial fixture')

    def run_git(self, *args, check=True):
        return subprocess.run(['git', *args], cwd=self.root, env=self.env,
                              text=True, capture_output=True, check=check, timeout=30)

    def git(self, *args):
        return self.run_git(*args).stdout.strip()

    def commit_file(self, name, content, message):
        (self.root / name).write_text(content + '\n', encoding='utf-8')
        self.git('add', '--', name)
        self.git('commit', '-m', message)
        return self.git('rev-parse', 'HEAD')

    def prepare_conflict(self):
        self.git('switch', '-c', 'feature')
        feature = self.commit_file('base.txt', 'feature', 'Feature edit')
        self.git('switch', 'main')
        main = self.commit_file('base.txt', 'main', 'Main edit')
        result = self.run_git('merge', '--no-edit', 'feature', check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.git('diff', '--name-only', '--diff-filter=U'), 'base.txt')
        return main, feature

    def test_merge_abort_restores_original_state(self):
        main, _ = self.prepare_conflict()
        self.git('merge', '--abort')
        self.assertEqual(self.git('rev-parse', 'HEAD'), main)
        self.assertEqual((self.root / 'base.txt').read_text(encoding='utf-8'), 'main\n')
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_conflict_resolution_preserves_both_parents(self):
        main, feature = self.prepare_conflict()
        self.commit_file('base.txt', 'main and feature', 'Resolve conflict')
        parents = self.git('rev-list', '--parents', '-n', '1', 'HEAD').split()[1:]
        self.assertEqual(parents, [main, feature])
        self.assertEqual((self.root / 'base.txt').read_text(encoding='utf-8'), 'main and feature\n')
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_revert_restores_content_without_rewriting_history(self):
        change = self.commit_file('base.txt', 'changed', 'Change fixture')
        self.git('revert', '--no-edit', change)
        self.assertEqual(self.git('rev-parse', 'HEAD^'), change)
        self.assertEqual(self.git('rev-parse', 'HEAD^{tree}'), self.git('rev-parse', self.base + '^{tree}'))
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_modify_delete_conflict_resolves_with_deletion(self):
        self.git('switch', '-c', 'feature')
        feature = self.commit_file('base.txt', 'edited', 'Edit fixture')
        self.git('switch', 'main')
        self.git('rm', '--', 'base.txt')
        self.git('commit', '-m', 'Delete fixture')
        main = self.git('rev-parse', 'HEAD')

        result = self.run_git('merge', '--no-edit', 'feature', check=False)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(self.git('rev-parse', 'MERGE_HEAD'), feature)
        self.assertEqual(self.git('diff', '--name-only', '--diff-filter=U'), 'base.txt')
        index = self.git('ls-files', '-u', '--', 'base.txt')
        self.assertEqual([line.split()[2] for line in index.splitlines()], ['1', '3'])

        self.git('rm', '--', 'base.txt')
        self.git('commit', '-m', 'Resolve by keeping deletion')

        self.assertEqual(self.git('rev-list', '--parents', '-n', '1', 'HEAD').split()[1:],
                         [main, feature])
        self.assertEqual(self.git('ls-files', '-u'), '')
        self.assertFalse((self.root / 'base.txt').exists())
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_cherry_pick_transfers_only_selected_change(self):
        self.git('switch', '-c', 'feature')
        selected = self.commit_file('selected.txt', 'selected', 'Selected change')
        self.commit_file('extra.txt', 'extra', 'Unrelated change')
        self.git('switch', 'main')
        main = self.commit_file('main.txt', 'main', 'Main change')
        self.git('cherry-pick', selected)
        self.assertEqual(self.git('rev-parse', 'HEAD^'), main)
        self.assertTrue((self.root / 'selected.txt').exists())
        self.assertFalse((self.root / 'extra.txt').exists())
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_rebase_keeps_independent_changes(self):
        self.git('switch', '-c', 'feature')
        before = self.commit_file('feature.txt', 'feature', 'Feature change')
        self.git('switch', 'main')
        main = self.commit_file('main.txt', 'main', 'Main change')
        self.git('switch', 'feature')
        self.git('rebase', 'main')
        self.assertNotEqual(self.git('rev-parse', 'HEAD'), before)
        self.assertEqual(self.git('rev-parse', 'HEAD^'), main)
        self.assertTrue((self.root / 'feature.txt').exists())
        self.assertTrue((self.root / 'main.txt').exists())
        self.assertEqual(self.git('status', '--porcelain'), '')

    def test_revert_merge_keeps_first_parent_tree(self):
        self.git('switch', '-c', 'feature')
        feature = self.commit_file('feature.txt', 'feature', 'Feature work')
        self.git('switch', 'main')
        main = self.commit_file('main.txt', 'main', 'Main work')
        self.git('merge', '--no-ff', '--no-edit', 'feature')
        merge = self.git('rev-parse', 'HEAD')
        parents = self.git('rev-list', '--parents', '-n', '1', merge).split()[1:]
        self.assertEqual(parents, [main, feature])
        self.assertTrue((self.root / 'feature.txt').is_file())

        self.git('revert', '--no-edit', '-m', '1', merge)

        self.assertEqual(self.git('rev-parse', 'HEAD^'), merge)
        self.assertEqual(self.git('rev-parse', 'HEAD^{tree}'),
                         self.git('rev-parse', main + '^{tree}'))
        self.assertEqual(self.git('status', '--porcelain'), '')


if __name__ == '__main__':
    unittest.main()
