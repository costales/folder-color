import ast
import unittest
from pathlib import Path
from types import SimpleNamespace


class FakeError(Exception):
    pass


class Cancel:
    def cancel(self):
        pass


class Item:
    def __init__(self, uri):
        self.uri = uri

    def get_uri(self):
        return self.uri

    def is_gone(self):
        return False


class File(Item):
    def __init__(self, uri):
        super().__init__(uri)
        self.attrs = {}

    def get_uri_scheme(self):
        return "file"

    def add_string_attribute(self, key, value):
        self.attrs[key] = value

    def get_string_attribute(self, key):
        return self.attrs.get(key)

    def invalidate_extension_info(self):
        pass


class ProviderTests(unittest.TestCase):
    browser = "Nautilus"

    def setUp(self):
        self.pending = []
        self.finished = []
        owner = self

        class Source:
            @staticmethod
            def new_for_uri(uri):
                return Source()

            def query_info_async(self, *args):
                owner.pending.append((self, args[-2], args[-1]))

            def query_info_finish(self, result):
                if result == "error":
                    raise FakeError()
                return SimpleNamespace(
                    get_attribute_as_string=lambda key: result.get(key)
                )

        ns = {
            "USE_CACHED_RESTORE": True,
            "Nautilus": SimpleNamespace(
                OperationResult=SimpleNamespace(
                    COMPLETE=0,
                    IN_PROGRESS=1,
                    FAILED=2,
                ),
                info_provider_update_complete_invoke=(
                    lambda *args: self.finished.append(args)
                ),
            ),
            "Gio": SimpleNamespace(
                File=Source,
                Cancellable=Cancel,
                FileQueryInfoFlags=SimpleNamespace(NONE=0),
            ),
            "GLib": SimpleNamespace(
                Error=FakeError, PRIORITY_DEFAULT_IDLE=200
            ),
        }
        source = (
            Path(__file__).parents[1] / "extension/folder-color.py"
        ).read_text()
        source = source.replace("Nautilus", self.browser)
        ns[self.browser] = ns["Nautilus"]
        cls = next(
            n
            for n in ast.parse(source).body
            if isinstance(n, ast.ClassDef) and n.name == "FolderColorMenu"
        )
        names = {
            "update_file_info_full",
            "_start_restore_info",
            "cancel_update",
            "_restore_info_ready",
            "_record_customization",
            "_check_generate_restore",
        }
        color = next(
            n
            for n in ast.parse(source).body
            if isinstance(n, ast.ClassDef) and n.name == "FolderColor"
        )
        getter = next(
            n
            for n in color.body
            if getattr(n, "name", "") == "get_is_modified"
        )
        getter.name = "_check_generate_restore"
        cls.body.append(getter)
        names.add("_check_generate_restore")
        cls.bases = []
        cls.body = [n for n in cls.body if getattr(n, "name", "") in names]
        exec(ast.unparse(cls), ns)
        self.provider = ns["FolderColorMenu"]()
        self.provider._restore_requests = {}
        self.provider._restore_revisions = {}
        self.provider.emit = lambda *args: None
        self.file = File("file:///test")
        self.handle = 123

    def start(self):
        return self.provider.update_file_info_full(
            self.provider,
            self.handle,
            object(),
            self.file,
        )

    def finish(self, result):
        source, callback, state = self.pending.pop(0)
        callback(source, result, state)

    def test_default_hidden(self):
        self.assertEqual(self.start(), 1)
        self.finish({})
        self.assertFalse(self.provider._check_generate_restore([self.file]))
        self.assertEqual(len(self.finished), 1)

    def test_customized_visible(self):
        self.start()
        self.finish({"metadata::emblems": "important"})
        self.assertTrue(self.provider._check_generate_restore([self.file]))

    def test_cancel(self):
        self.start()
        self.provider.cancel_update(self.provider, self.handle)
        self.finish("error")
        self.assertFalse(self.finished)

    def test_action_immediate_and_stale_query_restarted(self):
        self.start()
        self.provider._record_customization([self.file], True)
        self.assertTrue(self.provider._check_generate_restore([self.file]))
        self.finish({})
        self.assertFalse(self.finished)
        self.finish({"metadata::custom-icon-name": "orange"})
        self.assertTrue(self.provider._check_generate_restore([self.file]))
        self.provider._record_customization([self.file], False)
        self.assertFalse(self.provider._check_generate_restore([self.file]))

    def test_error_completes(self):
        self.start()
        self.finish("error")
        self.assertEqual(self.finished[0][-1], 2)

    def test_mixed_selection(self):
        other = File("file:///other")
        self.provider._record_customization([other], True)
        self.assertTrue(
            self.provider._check_generate_restore([self.file, other])
        )


class NemoProviderTests(ProviderTests):
    browser = "Nemo"


class CajaProviderTests(ProviderTests):
    browser = "Caja"


if __name__ == "__main__":
    unittest.main()
