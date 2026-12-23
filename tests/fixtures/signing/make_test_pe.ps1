# Compile a tiny unsigned console PE for signing integration tests ONLY.
param([Parameter(Mandatory=$true)][string]$OutPath)
$ErrorActionPreference = "Stop"
Add-Type -TypeDefinition "public class PhoneRemoteSigningFixture { public static int Main(string[] args) { return 0; } }" -OutputAssembly $OutPath -OutputType ConsoleApplication
