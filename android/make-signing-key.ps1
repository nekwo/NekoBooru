<#
.SYNOPSIS
    Make the key that every release of the phone app is signed with.

.DESCRIPTION
    Android installs an app over another one only if both were signed with the same key. Run this
    once, keep the folder, and give the key to GitHub with the two commands it prints at the end
    (see "The phone app's signing key" in README-BUILD.md).

    It writes three files: the keystore, the same as text for GitHub, and its password.

.PARAMETER Folder
    Where to keep the key. Not inside a repository. An existing key is never overwritten.

.EXAMPLE
    ./make-signing-key.ps1 "$HOME/nekobooru-signing-key"
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$Folder
)

$ErrorActionPreference = "Stop"
$folderPath = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Folder)

for ($parent = $folderPath; $parent; $parent = Split-Path -Parent $parent) {
    if (Test-Path -LiteralPath (Join-Path $parent ".git")) {
        throw "$folderPath is inside the repository $parent. The key must not end up in one: name another folder."
    }
}

$keystore = Join-Path $folderPath "nekobooru-signing-key.p12"
$keyFile = Join-Path $folderPath "ANDROID_SIGNING_KEY.txt"
$passwordFile = Join-Path $folderPath "ANDROID_SIGNING_PASSWORD.txt"
foreach ($file in $keystore, $keyFile, $passwordFile) {
    if (Test-Path -LiteralPath $file) { throw "$file is there already. It is not overwritten: phones may need that key." }
}

$java = @($env:JAVA_HOME, "$env:ProgramFiles\Android\Android Studio\jbr", "$env:LOCALAPPDATA\Programs\Android Studio\jbr") |
    Where-Object { $_ } | ForEach-Object { "$_/bin/keytool.exe", "$_/bin/keytool" } |
    Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
if (-not $java) { $java = (Get-Command keytool -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source }
if (-not $java) { throw "No keytool found. Set JAVA_HOME to a JDK 17+ (Android Studio's bundled JBR works)." }

New-Item -ItemType Directory -Force $folderPath | Out-Null
$random = New-Object byte[] 24
[Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($random)
[IO.File]::WriteAllText($passwordFile, [BitConverter]::ToString($random).Replace("-", ""))

& $java -genkeypair -storetype PKCS12 -keystore $keystore -storepass:file $passwordFile `
    -alias nekobooru -dname "CN=NekoBooru" -keyalg RSA -keysize 4096 -validity 36500
if ($LASTEXITCODE -ne 0) {
    Remove-Item -LiteralPath $passwordFile
    throw "keytool could not make the key (exit $LASTEXITCODE)."
}
[IO.File]::WriteAllText($keyFile, [Convert]::ToBase64String([IO.File]::ReadAllBytes($keystore)))
if ($env:OS -ne "Windows_NT") { chmod 600 $keystore $keyFile $passwordFile }

$origin = try { git -C $PSScriptRoot remote get-url origin 2>$null } catch { }
$repository = if ("$origin" -match "github\.com[:/](.+?)(\.git)?/?$") { $Matches[1] } else { "OWNER/REPOSITORY" }
$quoted = { param($path) "'" + $path.Replace("'", "''") + "'" }

Write-Host @"

The key is in $folderPath
Keep a copy of that folder somewhere else as well, and let nobody have it.

Give the key to GitHub with these two commands, in PowerShell:

  Get-Content -Raw $(& $quoted $keyFile) | gh secret set ANDROID_SIGNING_KEY --repo $repository
  Get-Content -Raw $(& $quoted $passwordFile) | gh secret set ANDROID_SIGNING_PASSWORD --repo $repository

If this key is lost, no new version can be installed over the ones signed with it: everybody has to
sync, uninstall the app and install it again. GitHub does not give a secret back.
"@
