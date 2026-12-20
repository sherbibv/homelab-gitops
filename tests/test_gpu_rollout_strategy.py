"""Clear the live default RollingUpdate object when switching to Recreate."""
import unittest
from test_gpu_app_allocation import render


class GpuRolloutStrategyTests(unittest.TestCase):
    def test_jellyfin_explicitly_removes_old_rolling_update_settings(self):
        strategy = render('media-services', 'jellyfin')['spec']['strategy']
        self.assertIn('rollingUpdate', strategy)
        self.assertIsNone(strategy['rollingUpdate'])
        self.assertEqual(strategy['type'], 'Recreate')

    def test_plex_explicitly_removes_old_rolling_update_settings(self):
        strategy = render('media-services', 'plex')['spec']['strategy']
        self.assertIn('rollingUpdate', strategy)
        self.assertIsNone(strategy['rollingUpdate'])
        self.assertEqual(strategy['type'], 'Recreate')
