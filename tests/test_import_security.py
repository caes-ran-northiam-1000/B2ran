import zipfile, pytest
from manas_notes.export import import_bundle

def test_zip_path_traversal_rejected(tmp_path):
    p = tmp_path / "bad.zip"
    with zipfile.ZipFile(p, "w") as z: z.writestr("notes/../../evil.json", "{}")
    with pytest.raises(ValueError): import_bundle(p)
