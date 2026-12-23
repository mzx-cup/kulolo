# Throwaway code-signing certificate for offline tests ONLY. Not trusted, never released.
param([Parameter(Mandatory=$true)][string]$OutPath, [Parameter(Mandatory=$true)][string]$Password)
$ErrorActionPreference = "Stop"
$rsa = [System.Security.Cryptography.RSA]::Create(2048)
$req = [System.Security.Cryptography.X509Certificates.CertificateRequest]::new("CN=PhoneRemoteLocalTest", $rsa, [System.Security.Cryptography.HashAlgorithmName]::SHA256, [System.Security.Cryptography.RSASignaturePadding]::Pkcs1)
$req.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]::new($false, $false, 0, $false))
$req.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509KeyUsageExtension]::new([System.Security.Cryptography.X509Certificates.X509KeyUsageFlags]::DigitalSignature, $true))
$oids = New-Object System.Security.Cryptography.OidCollection
[void]$oids.Add((New-Object System.Security.Cryptography.Oid "1.3.6.1.5.5.7.3.3"))
$req.CertificateExtensions.Add([System.Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]::new($oids, $false))
$now = [DateTimeOffset]::UtcNow
$cert = $req.CreateSelfSigned($now.AddMinutes(-5), $now.AddDays(1))
try { [IO.File]::WriteAllBytes($OutPath, $cert.Export([System.Security.Cryptography.X509Certificates.X509ContentType]::Pfx, $Password)); Write-Output $cert.Thumbprint }
finally { $cert.Dispose(); $rsa.Dispose() }
