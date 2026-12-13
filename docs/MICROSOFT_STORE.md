# Microsoft Store (MSIX)

PlumbCenter's Windows exe is not code-signed. The Microsoft Store certifies and signs MSIX packages
for free, so each release also builds an unsigned MSIX for Store submission. An unsigned MSIX cannot
be installed directly; it is not a release asset.

1. Reserve the name **PlumbCenter** in [Partner Center](https://partner.microsoft.com/dashboard)
   (a free individual developer account is enough).
2. In Partner Center, open the app's **Product identity** page and copy `Package/Identity/Name`,
   `Package/Identity/Publisher` and `Package/Properties/PublisherDisplayName` into these repository
   variables (GitHub: Settings > Secrets and variables > Actions > Variables):
   `MSIX_IDENTITY_NAME`, `MSIX_PUBLISHER`, `MSIX_PUBLISHER_DISPLAY_NAME`.
   Without them the package uses `Plumbnote.PlumbCenter`, `CN=Plumbnote` and `Plumbnote`, which the
   Store will reject.
3. Push a release tag. When the `Release` workflow finishes, download the `plumbcenter-msix` artifact
   from its run page.
4. In Partner Center, create a submission and upload `PlumbCenter-<version>.msix` from the artifact.

Local build (Windows SDK needed for `makeappx.exe`): `packaging/build.ps1`, then
`python packaging/make_msix.py`.
