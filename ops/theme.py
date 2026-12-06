import json, zipfile
from pathlib import Path


def build(out):
    root = Path(__file__).resolve().parents[1] / "midnight"
    version = json.loads((root / "package.json").read_text())["version"]
    with zipfile.ZipFile(out, "w") as z:

        def add(name, data):
            z.writestr(zipfile.ZipInfo(name), data)

        for name in ["package.json", "README.md", "theme.json", "icon.png"]:
            add("extension/" + name, (root / name).read_bytes())
        add(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="png" ContentType="image/png"/><Default Extension="json" ContentType="application/json"/><Default Extension="md" ContentType="text/markdown"/><Default Extension="vsixmanifest" ContentType="text/xml"/></Types>',
        )
        add(
            "extension.vsixmanifest",
            f'''<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
        <Metadata><Identity Language="en-US" Id="midnight" Publisher="dotdirfm" Version="{version}"/><DisplayName>DotDir Midnight</DisplayName><Description>Dark color theme</Description><Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="^1.80.0"/></Properties></Metadata>
        <Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation><Dependencies/>
        <Assets><Asset Type="Microsoft.VisualStudio.Services.Icons.Default" Path="extension/icon.png" Addressable="true"/><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets></PackageManifest>''',
        )


if __name__ == "__main__":
    build("midnight.dotdirext")
