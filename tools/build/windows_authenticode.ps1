[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][ValidateSet("sign", "verify")][string]$Mode,
    [string]$PfxPath = "",
    [Parameter(Mandatory = $true)][string]$FilesJson,
    [Parameter(Mandatory = $true)][string]$ResultPath,
    [string]$TimestampUrl = ""
)

# Used by tools/build/signing.py. Keep the PFX password in the inherited
# PHONE_REMOTE_SIGN_PASSWORD environment variable, never in argv or output.
$ErrorActionPreference = "Stop"
$files = @(Get-Content -LiteralPath $FilesJson -Raw -Encoding UTF8 | ConvertFrom-Json)
if ($files.Count -eq 0) { throw "No files to process" }
$results = @()

if ($Mode -eq "sign") {
    if ([string]::IsNullOrWhiteSpace($PfxPath)) { throw "PfxPath is required for sign" }
    if (-not (Test-Path -LiteralPath $PfxPath -PathType Leaf)) { throw "PFX file not found" }
    $password = $env:PHONE_REMOTE_SIGN_PASSWORD
    if ($null -eq $password) { $password = "" }
    $flags = [System.Security.Cryptography.X509Certificates.X509KeyStorageFlags]::EphemeralKeySet
    $cert = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2 -ArgumentList $PfxPath, $password, $flags
    try {
        if (-not $cert.HasPrivateKey) { throw "PFX does not contain a private key" }
        foreach ($file in $files) {
            $signArgs = @{
                FilePath = [string]$file
                Certificate = $cert
                HashAlgorithm = "SHA256"
            }
            if (-not [string]::IsNullOrWhiteSpace($TimestampUrl)) {
                $signArgs.TimestampServer = $TimestampUrl
            }
            $null = Set-AuthenticodeSignature @signArgs
            # Read the signature back from disk: Set-AuthenticodeSignature can
            # report the supplied cert even if an existing PE signature wins.
            $sig = Get-AuthenticodeSignature -LiteralPath ([string]$file)
            $actualThumb = ""
            if ($null -ne $sig.SignerCertificate) { $actualThumb = [string]$sig.SignerCertificate.Thumbprint }
            $results += [pscustomobject]@{
                file = [string]$file
                status = [string]$sig.Status
                message = [string]$sig.StatusMessage
                thumbprint = $actualThumb
                expectedThumbprint = [string]$cert.Thumbprint
            }
        }
    } finally {
        $cert.Dispose()
    }
} else {
    foreach ($file in $files) {
        $sig = Get-AuthenticodeSignature -LiteralPath ([string]$file)
        $thumb = ""
        if ($null -ne $sig.SignerCertificate) { $thumb = [string]$sig.SignerCertificate.Thumbprint }
        $results += [pscustomobject]@{
            file = [string]$file
            status = [string]$sig.Status
            message = [string]$sig.StatusMessage
            thumbprint = $thumb
        }
    }
}

$json = ConvertTo-Json -InputObject @($results) -Compress -Depth 3
Set-Content -LiteralPath $ResultPath -Value $json -Encoding UTF8