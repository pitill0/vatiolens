import io
import tarfile
import unittest
from edge_portability import elf_machine, verify_archive, BINARIES


def elf(machine=183):
    b=bytearray(64);b[:6]=b'\x7fELF\x02\x01';b[18:20]=machine.to_bytes(2,'little');return bytes(b)


def archive(machine=183,extra=False,symlink=False):
    buf=io.BytesIO()
    with tarfile.open(fileobj=buf,mode='w:gz') as t:
        for name in BINARIES+(('unexpected',) if extra else ()):
            i=tarfile.TarInfo(name);i.mode=0o755;data=elf(machine);i.size=len(data)
            if symlink:i.type=tarfile.SYMTYPE;i.linkname='/tmp/other';i.size=0
            t.addfile(i,io.BytesIO(data))
    return buf.getvalue()


class Tests(unittest.TestCase):
    def test_elf(self):self.assertEqual(elf_machine(elf()),183)
    def test_invalid_elf(self):
        with self.assertRaises(RuntimeError):elf_machine(b'not elf')
    def test_archive(self):self.assertEqual(len(verify_archive(archive())),64)
    def test_reject_wrong_arch(self):
        with self.assertRaises(RuntimeError):verify_archive(archive(62))
    def test_reject_extra_or_symlinks(self):
        for a in (archive(extra=True),archive(symlink=True)):
            with self.assertRaises(RuntimeError):verify_archive(a)

if __name__=='__main__':unittest.main()
