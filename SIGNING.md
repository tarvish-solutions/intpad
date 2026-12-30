# Making IntPad install without "untrusted" warnings

Operating systems only trust apps that are signed with a certificate from a
company they recognise. This needs paid accounts that belong to you; nothing
here can be skipped by code alone.

## macOS - Developer ID + notarization (US$99 / year)
1. Join the Apple Developer Program (developer.apple.com/programs).
2. In Xcode > Settings > Accounts > Manage Certificates, create a
   **Developer ID Application** certificate.
3. Create an app-specific password at appleid.apple.com, then store it once:
   `xcrun notarytool store-credentials intpad-notary --apple-id YOU --team-id TEAMID`
4. Build, sign and notarize:
   `INTPAD_SIGN_ID="Developer ID Application: Your Name (TEAMID)" INTPAD_NOTARY_PROFILE=intpad-notary bash build_mac.sh`
Result: the DMG opens with no warning, even when downloaded.

## Windows - code signing
Without it, SmartScreen shows "Windows protected your PC". Signing puts the
certificate holder's verified name on the app. A new certificate, EV included,
still has to build download reputation before the warning stops.

### Free for open source: SignPath Foundation
[SignPath Foundation](https://signpath.org/terms) signs open-source projects at
no cost. Check the current terms before applying. In brief:

- an OSI-approved license and a public source repository
- at least one release already published (unsigned is fine)
- builds run automatically from that repository (for example GitHub Actions)
- multi-factor sign-in for everyone on the project
- Windows shows **SignPath Foundation** as the publisher, not your name

SignPath signs on its own service, so this route does not use `sign.ps1`.
The paid certificates below do.

Steps:

1. Put this folder in a public GitHub repository. `.github/workflows/build.yml`
   then builds and tests the Windows and Ubuntu files on every push.
2. Push the tag `v1.0.0`. The build prepares a draft release; check it, then
   publish it on GitHub. This first one is unsigned.
3. Apply at [signpath.org](https://signpath.org/).
4. Once approved, add these on GitHub under **Settings > Secrets and variables
   > Actions**. Never put the token in a file.
   - Secret: `SIGNPATH_API_TOKEN`
   - Variables: `SIGNPATH_ORGANIZATION_ID`, `SIGNPATH_PROJECT_SLUG`,
     `SIGNPATH_POLICY_SLUG`
5. In SignPath, use this as the project's default artifact configuration:

   ```xml
   <artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
     <zip-file>
       <pe-file path="*.exe">
         <authenticode-sign/>
       </pe-file>
     </zip-file>
   </artifact-configuration>
   ```

From then on, each version tag produces a signed app and installer. The build
waits up to an hour per file if SignPath asks you to approve the request. The
uninstaller inside the installer stays unsigned on this route.

### 1. Get a certificate (individual in India)
Prices are from the vendor pages on 24 December 2026, in USD, before tax.

| Option | Price per year | Notes |
| --- | --- | --- |
| [SSL.com IV](https://www.ssl.com/products/software-integrity/code-signing/iv/) + [eSigner](https://www.ssl.com/guide/esigner-pricing-for-code-signing/) cloud signing | $129 + about $180 | Government ID. The vendor says eSigner CKA works with signtool. |
| [Certum Standard, cloud](https://certum.store/standard-code-signing-in-the-cloud.html) | from $249 | Issued to a person. Needs the SimplySign apps. |
| [Certum Open Source, cloud](https://certum.store/open-source-code-signing-on-simplysign.html) | $58 | For open-source apps. Name shows as "Open Source Developer ...". |

Before paying, ask the seller to confirm that they accept your ID and payment
from India, and that signing works with `signtool.exe` on Windows.

Azure Artifact Signing is not an option here: individuals must be in the US or
Canada.

The name Windows shows is the one on the ID you submit. The installer currently
says "Vikas Konaparthi" (`AppPublisher` in `installer_windows.iss`, and
`version_info.txt`); make them match.

### 2. Build signed
Install the seller's signing app (eSigner CKA or SimplySign Desktop), sign in,
then find the certificate's thumbprint:

```powershell
Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert | Format-List Subject, Thumbprint
```

Set it and build:

```powershell
$env:INTPAD_CERT_SHA1="PASTE_THUMBPRINT_HERE"; powershell -ExecutionPolicy Bypass -File .\build_windows.ps1
```

This signs the app, installer and uninstaller, then updates the website. If
Windows does not trust the signature, the website is left unchanged.

An older `.pfx` certificate works too: set `INTPAD_PFX` and `INTPAD_PFX_PASSWORD`.
`signtool.exe` comes with the Windows SDK.

## Linux
Ubuntu does not block a downloaded `.deb`, so there is nothing to sign.

## Hosting
`.github/workflows/website.yml` publishes `site/`, downloads included, with
GitHub Pages. Turn it on once under **Settings > Pages > Source: GitHub
Actions**. Any other static host works too: upload the whole `site/` folder.
