#requires -Version 5.1
# Compatibility entry for existing local scripts.
& (Join-Path $PSScriptRoot 'mimiscore.ps1') @args
