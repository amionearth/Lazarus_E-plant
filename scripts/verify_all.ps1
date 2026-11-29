# SPROUT Master Verification Script
Write-Host "============================================================"
Write-Host "SPROUT VERIFICATION SUITE"
Write-Host "============================================================"

$ErrorActionPreference = "Continue"

Write-Host "`n[STEP 1/3] Running SPROUT Doctor..."
python -m sprout doctor
$doc_res = $LASTEXITCODE

Write-Host "`n[STEP 2/3] Checking Ollama Models..."
python -m sprout models
$mod_res = $LASTEXITCODE

Write-Host "`n[STEP 3/3] Executing Automated Pytest Suite..."
python -m pytest tests -v
$tst_res = $LASTEXITCODE

Write-Host "`n============================================================"
Write-Host "SUMMARY OF VERIFICATION"
Write-Host "============================================================"
Write-Host "Doctor Check    : $(if ($doc_res -eq 0) { 'PASS' } else { 'WARN/FAIL' })"
Write-Host "Model Status    : $(if ($mod_res -eq 0) { 'PASS' } else { 'WARN/FAIL' })"
Write-Host "Automated Tests : $(if ($tst_res -eq 0) { 'PASS' } else { 'FAIL' })"

if ($tst_res -eq 0) {
    Write-Host "`nSPROUT SYSTEM VERIFICATION SUCCESSFUL."
    exit 0
} else {
    Write-Host "`nSPROUT SYSTEM VERIFICATION FAILED."
    exit 1
}
