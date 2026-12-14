# Run from the project root with PowerShell and a Chinese SAPI voice.
$ErrorActionPreference = 'Stop'
$target = Join-Path (Get-Location) 'build/sapi'
if (Test-Path -LiteralPath $target) {throw 'Choose a fresh checkout or archive build/sapi before running again.'}
$voice=New-Object -ComObject SAPI.SpVoice
$zh=$voice.GetVoices("Language=804")
if ($zh.Count -eq 0) {throw "Chinese SAPI voice not installed."}
$voice.Voice=$zh.Item(0)
python -m voice_eval demo --out build/sapi-seed
if ($LASTEXITCODE -ne 0){throw 'Demo generation failed'}
$doc=Get-Content -Raw -Encoding UTF8 'build/sapi-seed/pairs.json' | ConvertFrom-Json
$doc.mode='local-audio'
$doc.base_id=$voice.Voice.GetDescription()+' rate 0'
$doc.trial_id=$voice.Voice.GetDescription()+' rate 2'
$doc.asr_version='not-measured'
$doc.speaker_version='not-measured'
New-Item -ItemType Directory -Path $target | Out-Null
foreach($pair in $doc.pairs){
    $pair.speaker_ref=$null
    $pair.eval_ref_id='none'
    $pair.condition_id=$voice.Voice.GetDescription()
    foreach($side in @('base','trial')){
        $item=$pair.$side
        $item.asr=$null
        $item.embedding=$null
        $item.eval_ref_id=$pair.eval_ref_id
        $item.condition_id=$pair.condition_id
        $file=$pair.id+'-'+$side+'.wav'
        $path=Join-Path $target $file
        $stream=New-Object -ComObject SAPI.SpFileStream
        $stream.Format.Type=22
        $stream.Open($path,3,$false)
        try {
            $voice.AudioOutputStream=$stream
            $voice.Rate=if($side -eq 'base'){0}else{2}
            $null=$voice.Speak($item.spoken,0)
        } finally { $stream.Close() }
        $item | Add-Member -NotePropertyName wav -NotePropertyValue $file
        $item | Add-Member -NotePropertyName sha256 -NotePropertyValue (Get-FileHash -Algorithm SHA256 $path).Hash.ToLowerInvariant()
    }
}
[System.IO.File]::WriteAllText((Join-Path $target 'pairs.json'),($doc|ConvertTo-Json -Depth 12),[System.Text.UTF8Encoding]::new($false))
python -m voice_eval score build/sapi/pairs.json --out build/sapi-report
if ($LASTEXITCODE -ne 0){throw 'Audio inspection failed'}
