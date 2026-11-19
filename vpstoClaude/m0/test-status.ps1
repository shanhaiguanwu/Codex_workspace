param([string] $Preview)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName PresentationFramework, PresentationCore, WindowsBase
[void][Reflection.Assembly]::LoadFrom((Join-Path $PSScriptRoot 'build\m0-status.exe'))
$id = [guid]::NewGuid().ToString('B').ToUpperInvariant()
$pipe = "vpstoClaude.M0.Test.$id"
$worker = $null

function Start-StatusWorker {
    Start-Process -FilePath (Join-Path $PSScriptRoot 'build\m0-lock.exe') -ArgumentList 'status-console', $id -PassThru -WindowStyle Hidden
}

function Wait-Snapshot {
    param([bool] $Present)
    for ($attempt = 0; $attempt -lt 8; $attempt++) {
        $snapshot = [StatusClient]::QueryAsync($pipe).GetAwaiter().GetResult()
        if (($null -ne $snapshot) -eq $Present) { return ,$snapshot }
    }
    throw "Expected snapshot present=$Present."
}

function Wait-WindowText {
    param([Windows.Controls.TextBlock] $Field, [string] $Expected)
    $deadline = [DateTime]::UtcNow.AddSeconds(5)
    do {
        [void][Windows.Threading.Dispatcher]::CurrentDispatcher.Invoke(
            [Action]{}, [Windows.Threading.DispatcherPriority]::Background)
        if ($Field.Text -eq $Expected) { return }
        Start-Sleep -Milliseconds 30
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "The window did not show '$Expected'. Current text: '$($Field.Text)'."
}

try {
    if ($null -ne [StatusClient]::QueryAsync($pipe).GetAwaiter().GetResult()) { throw 'Unexpected service before launch.' }
    $worker = Start-StatusWorker
    $initial = Wait-Snapshot $true
    "Initial service response: $($initial -join ',')"

    $badClient = [IO.Pipes.NamedPipeClientStream]::new('.', $pipe, [IO.Pipes.PipeDirection]::InOut)
    try {
        $badClient.Connect(1000)
        $badClient.Write([byte[]](1, 0), 0, 2)
        try { $badReply = $badClient.ReadByte() } catch [IO.IOException] { $badReply = -1 }
        if ($badReply -ne -1) { throw 'Malformed request received a response.' }
    } finally { $badClient.Dispose() }
    $null = Wait-Snapshot $true
    'Malformed request rejected, subsequent query succeeds.'

    $window = [StatusWindow]::new($pipe)
    $body = [Windows.Controls.StackPanel]$window.Content
    $window.Show()
    if ($initial[3] -eq 0) {
        $onlineDetail = '控制服务在线，暂时无法读取过滤策略。'
    } elseif ($initial[3] -eq 1) {
        $onlineDetail = '未发现 M0 基础过滤策略。'
    } else {
        throw 'Run the smoke test with no active M0 policy.'
    }
    Wait-WindowText $body.Children[1] $onlineDetail
    Stop-Process -InputObject $worker
    $worker.WaitForExit()
    Wait-WindowText $body.Children[1] '无法获取控制服务状态。'
    if ($body.Children[0].Text -ne '保护状态未知' -or
        $body.Children[2].Text -ne '隧道会话状态未知') { throw 'Stale state remained visible.' }
    $worker = Start-StatusWorker
    Wait-WindowText $body.Children[1] $onlineDetail
    'Live window switches on status process stop and restart.'

    $renderState = [StatusWindow].GetMethod('ShowSnapshot', [Reflection.BindingFlags]'NonPublic, Instance')
    $renderState.Invoke($window, (,([byte[]](77, 48, 1, 2, 2))))
    if ($body.Children[0].Text -ne '已读到锁定规则') { throw 'Locked state text missing.' }
    $renderState.Invoke($window, (,$null))
    if ($body.Children[0].Text -ne '保护状态未知' -or
        $body.Children[2].Text -ne '隧道会话状态未知') { throw 'Stale state remained visible.' }
    if ($Preview) {
        $body.Background = [Windows.SystemColors]::WindowBrush
        $body.Measure([Windows.Size]::new(424, 240))
        $body.Arrange([Windows.Rect]::new(0, 0, 424, 240))
        $body.UpdateLayout()
        $bitmap = [Windows.Media.Imaging.RenderTargetBitmap]::new(424, 240, 96, 96,
            [Windows.Media.PixelFormats]::Pbgra32)
        $bitmap.Render($body)
        $png = [Windows.Media.Imaging.PngBitmapEncoder]::new()
        $png.Frames.Add([Windows.Media.Imaging.BitmapFrame]::Create($bitmap))
        $output = [IO.File]::Create($Preview)
        try { $png.Save($output) } finally { $output.Dispose() }
    }
    $window.Close()
    $null = Wait-Snapshot $true
    if ($worker.HasExited) { throw 'Closing window stopped the status process.' }
    'Window close leaves status process reachable; unavailable snapshot clears old UI state.'

} finally {
    if ($window -and $window.IsVisible) { $window.Close() }
    if ($null -ne $worker -and !$worker.HasExited) { Stop-Process -InputObject $worker }
}
