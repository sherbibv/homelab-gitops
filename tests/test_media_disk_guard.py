"""Media disk identity guard: the rendered guard, and the guard actually executed.

`hostPath: type: Directory` is satisfied by the plain mountpoint directory a disk
leaves behind when it is not mounted, so every media workload starts on the OS disk
and writes there. The guard refuses to start the workload unless each declared disk
is provably the filesystem it claims to be:

1. the disk root's marker file exists,
2. its content names the declared identity, and
3. the disk root does not sit on the same filesystem as the appdata/config mount.

The last condition is what a marker alone cannot give: a marker copied onto the OS
disk, or an unmounted mountpoint that still carries one, passes 1 and 2.

The fixture tests execute the rendered script against disposable directories, never
against a real disk: /dev/shm stands in for a mounted data disk because it is a
different filesystem from the temp directory used as the appdata mount.
"""
import glob
import os
import pathlib
import subprocess
import tempfile
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
HELM = os.environ.get('HELM', 'helm')
SHM = pathlib.Path('/dev/shm')
MARKER = '.media-disk-identity'


def render(chart):
    result = subprocess.run(
        [HELM, 'template', chart.name, str(chart)], text=True, capture_output=True
    )
    if result.returncode:
        raise AssertionError(result.stderr)
    return [doc for doc in yaml.safe_load_all(result.stdout) if doc]


def deployments():
    """Every chart in the repo that renders a Deployment, rendered with its defaults.

    Vendored wrapper charts need `helm dependency build` and ship no workload of
    their own; the media consumers are local charts.
    """
    for values in sorted(glob.glob(str(ROOT / 'charts/apps/*/*/values.yaml'))):
        chart = pathlib.Path(values).parent
        if not (chart / 'Chart.yaml').is_file():
            continue
        if yaml.safe_load((chart / 'Chart.yaml').read_text()).get('dependencies'):
            continue
        for doc in render(chart):
            if doc.get('kind') == 'Deployment':
                yield chart, doc


def pod_spec(doc):
    return doc['spec']['template']['spec']


def guard_container(doc):
    for container in pod_spec(doc).get('initContainers') or []:
        if container['name'] == 'verify-media-disks':
            return container
    return None


def media_volumes(doc):
    """hostPath volumes that point into media, by volume name."""
    return {
        volume['name']: volume['hostPath']['path']
        for volume in pod_spec(doc).get('volumes') or []
        if 'hostPath' in volume and volume['hostPath']['path'].startswith('/mnt/media')
    }


def declared_disks(doc):
    """The guard's own view: `/disk-0=media-1` -> the host path it is mounted from."""
    container = guard_container(doc)
    value = next(item['value'] for item in container['env'] if item['name'] == 'MEDIA_GUARD_DISKS')
    mounts = {mount['mountPath']: mount['name'] for mount in container['volumeMounts']}
    volumes = {volume['name']: volume for volume in pod_spec(doc).get('volumes') or []}
    disks = []
    for entry in value.split():
        mount_path, identity = entry.split('=')
        volume = volumes[mounts[mount_path]]
        disks.append((volume['hostPath']['path'], identity))
    return disks


class MediaMountInventoryTest(unittest.TestCase):
    def test_every_chart_that_mounts_media_ships_the_guard(self):
        seen = []
        for chart, doc in deployments():
            paths = media_volumes(doc)
            if not paths:
                continue
            seen.append(str(chart.relative_to(ROOT)))
            with self.subTest(chart=str(chart.relative_to(ROOT))):
                self.assertIsNotNone(guard_container(doc), 'media mount without a disk guard')
        self.assertEqual(
            sorted(seen),
            [
                'charts/apps/home-automation/frigate',
                'charts/apps/media-management/bazarr',
                'charts/apps/media-management/qbittorrent',
                'charts/apps/media-management/qui',
                'charts/apps/media-management/radarr',
                'charts/apps/media-management/sonarr',
                'charts/apps/media-services/jellyfin',
                'charts/apps/media-services/plex',
                'charts/apps/utility-services/homepage',
            ],
            'the media-mount inventory changed; guard the new consumer or explain it',
        )

    def test_each_media_volume_is_covered_by_a_declared_disk(self):
        """A mount added without a matching `mediaDisks` entry would be unguarded."""
        for chart, doc in deployments():
            container = guard_container(doc)
            if not container:
                continue
            disks = [path for path, _ in declared_disks(doc)]
            for name, path in media_volumes(doc).items():
                with self.subTest(chart=str(chart.relative_to(ROOT)), volume=name):
                    self.assertTrue(
                        any(path == disk or path.startswith(disk + '/') for disk in disks),
                        f'{path} is not on a declared disk {disks}',
                    )

    def test_guard_never_creates_a_directory_or_a_marker(self):
        for chart, doc in deployments():
            container = guard_container(doc)
            if not container:
                continue
            spec = pod_spec(doc)
            guard_mounts = {mount['name'] for mount in container['volumeMounts']}
            with self.subTest(chart=str(chart.relative_to(ROOT))):
                for volume in spec.get('volumes') or []:
                    host_path = volume.get('hostPath')
                    if not host_path or volume['name'] not in guard_mounts:
                        continue
                    self.assertEqual(host_path.get('type'), 'Directory')
                script = container['args'][0]
                self.assertIn('media-mount-guard', script)
                # the guard reads the marker; anything that writes it is the bug
                self.assertNotRegex(script, r'(>|>>|tee|touch|mkdir)\s*"?\$?\{?marker')
                self.assertNotIn('mkdir', script)

    def test_guard_container_is_unprivileged(self):
        for chart, doc in deployments():
            container = guard_container(doc)
            if not container:
                continue
            context = container.get('securityContext') or {}
            with self.subTest(chart=str(chart.relative_to(ROOT))):
                self.assertFalse(context.get('privileged'))
                self.assertFalse(context.get('allowPrivilegeEscalation'))
                self.assertTrue(context.get('readOnlyRootFilesystem'))
                for mount in container['volumeMounts']:
                    self.assertTrue(mount.get('readOnly'), mount)
                volumes = {volume['name']: volume for volume in pod_spec(doc).get('volumes') or []}
                for mount in container['volumeMounts']:
                    volume = volumes[mount['name']]
                    self.assertTrue(
                        'persistentVolumeClaim' in volume
                        or (volume.get('hostPath') or {}).get('type') == 'Directory',
                        f'{mount["name"]} is neither appdata nor a plain directory mount',
                    )

    def test_the_guard_script_is_one_script(self):
        scripts = {}
        for chart, doc in deployments():
            container = guard_container(doc)
            if container:
                scripts[str(chart.relative_to(ROOT))] = container['args'][0]
        self.assertEqual(len(set(scripts.values())), 1, 'guard script drifted between charts')


class MediaDiskGuardExecutionTest(unittest.TestCase):
    """Disposable mounts: the guard's verdicts, not its prose."""

    @classmethod
    def setUpClass(cls):
        cls.script = next(
            container['args'][0]
            for _, doc in deployments()
            for container in (guard_container(doc),)
            if container
        )
        cls.root_disk = pathlib.Path(tempfile.mkdtemp(prefix='media-guard-rootdisk-'))
        # /dev/shm is a different filesystem, so a directory there is "a mounted disk"
        cls.disk = pathlib.Path(tempfile.mkdtemp(prefix='media-guard-disk-', dir=str(SHM)))
        if os.stat(str(cls.root_disk)).st_dev == os.stat(str(cls.disk)).st_dev:
            raise unittest.SkipTest('no second filesystem available for a disposable disk')

    @classmethod
    def tearDownClass(cls):
        for path in (cls.root_disk, cls.disk):
            subprocess.run(['rm', '-rf', str(path)], check=False)

    def run_guard(self, *mounts):
        env = dict(os.environ)
        env['MEDIA_GUARD_CONFIG'] = str(self.root_disk)
        env['MEDIA_GUARD_DISKS'] = ' '.join(f'{path}={identity}' for path, identity in mounts)
        return subprocess.run(
            ['/bin/sh', '-c', self.script], env=env, text=True, capture_output=True
        )

    def disk_with_marker(self, name, content):
        path = self.disk / name
        path.mkdir()
        self.addCleanup(lambda: subprocess.run(['rm', '-rf', str(path)], check=False))
        if content is not None:
            (path / MARKER).write_text(content)
        return path

    def test_correct_disk_starts_the_workload(self):
        path = self.disk_with_marker('media-1', 'media-1\n')
        result = self.run_guard((path, 'media-1'))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('is media-1', result.stdout)

    def test_absent_mountpoint_blocks_the_workload(self):
        """An unmounted disk leaves nothing: the container must not start at all."""
        result = self.run_guard((self.disk / 'not-mounted', 'media-1'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('is not a directory', result.stderr)

    def test_plain_directory_on_the_root_disk_blocks_the_workload(self):
        """The regression this guard exists for: type: Directory accepts the mountpoint."""
        plain = self.root_disk / 'mnt-media-1'
        plain.mkdir()
        result = self.run_guard((plain, 'media-1'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('root filesystem', result.stderr)

    def test_marker_on_the_root_disk_is_not_an_identity(self):
        """A marker copied onto the OS disk satisfies "the file exists"; the device check does not."""
        plain = self.root_disk / 'mnt-media-1-stray'
        plain.mkdir()
        (plain / MARKER).write_text('media-1\n')
        result = self.run_guard((plain, 'media-1'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('root filesystem', result.stderr)

    def test_swapped_disk_blocks_the_workload(self):
        """media-2 mounted where media-1 is expected is a different filesystem."""
        wrong = self.disk_with_marker('media-2', 'media-2\n')
        result = self.run_guard((wrong, 'media-1'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('does not name media-1', result.stderr)

    def test_missing_identity_blocks_the_workload(self):
        bare = self.disk_with_marker('unnamed', None)
        result = self.run_guard((bare, 'media-1'))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('is missing', result.stderr)

    def test_a_late_mount_is_only_seen_by_a_second_check(self):
        """nofail mounts can land after the pod starts; the first verdict stands until a restart."""
        late = self.disk / 'late-media-1'
        self.addCleanup(lambda: subprocess.run(['rm', '-rf', str(late)], check=False))
        first = self.run_guard((late, 'media-1'))
        self.assertNotEqual(first.returncode, 0)
        late.mkdir()
        (late / MARKER).write_text('media-1\n')
        second = self.run_guard((late, 'media-1'))
        self.assertEqual(second.returncode, 0, second.stderr)

    def test_every_disk_must_validate(self):
        good = self.disk_with_marker('multi-good', 'media-1\n')
        wrong = self.disk_with_marker('multi-wrong', 'media-1\n')
        result = self.run_guard((good, 'media-1'), (wrong, 'media-2'))
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout.count('media-guard:'), 1, 'fail-fast expected')

    def test_empty_disk_list_blocks_the_workload(self):
        """A chart wired without mediaDisks must not silently skip the check."""
        env = dict(os.environ, MEDIA_GUARD_CONFIG=str(self.root_disk), MEDIA_GUARD_DISKS='')
        result = subprocess.run(
            ['/bin/sh', '-c', self.script], env=env, text=True, capture_output=True
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('empty', result.stderr)


if __name__ == '__main__':
    unittest.main()
