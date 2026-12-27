import stat
import unittest
import zipfile

from zip_safety import inspect_members, require_space, ZIP_STORAGE_RESERVE


class ZipSafetyTests(unittest.TestCase):
    def test_large_expanded_zip_has_no_fixed_size_ceiling(self):
        member = zipfile.ZipInfo("repository.example/large-data.bin")
        member.file_size = 512 * 1024 * 1024
        self.assertEqual(inspect_members([member]), 512 * 1024 * 1024)

    def test_allows_large_archive_when_device_has_room(self):
        expanded = 700 * 1024 * 1024
        free = expanded + ZIP_STORAGE_RESERVE + 64 * 1024 * 1024
        self.assertTrue(require_space(expanded, free))

    def test_blocks_only_when_real_free_space_is_insufficient(self):
        with self.assertRaisesRegex(ValueError, "Not enough free internal storage"):
            require_space(700 * 1024 * 1024, 700 * 1024 * 1024)

    def test_unknown_free_space_is_not_misreported_as_a_size_limit(self):
        self.assertFalse(require_space(2 * 1024 * 1024 * 1024, None))

    def test_blocks_path_traversal(self):
        for name in ("../escape.txt", "repository/../../escape.txt", "/absolute.txt", "C:/drive.txt"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "unsafe path"):
                    inspect_members([zipfile.ZipInfo(name)])

    def test_blocks_symbolic_links(self):
        member = zipfile.ZipInfo("repository.example/link")
        member.external_attr = (stat.S_IFLNK | 0o777) << 16
        with self.assertRaisesRegex(ValueError, "symbolic link"):
            inspect_members([member])


if __name__ == "__main__":
    unittest.main()
