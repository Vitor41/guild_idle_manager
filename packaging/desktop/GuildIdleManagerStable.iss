#ifndef PayloadDir
  #error PayloadDir is required
#endif
#ifndef CandidateOutput
  #error CandidateOutput is required
#endif
#ifndef MarkerFile
  #error MarkerFile is required
#endif
#ifndef StableVersion
  #define StableVersion "1.0.0"
#endif
#ifndef StableAppId
  #define StableAppId "org.guildidlemanager.stable"
#endif

[Setup]
AppId={#StableAppId}
AppName=Guild Idle Manager
AppVersion={#StableVersion}
DefaultDirName={localappdata}\Programs\GuildIdleManagerStable
DisableDirPage=yes
UsePreviousAppDir=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#CandidateOutput}
OutputBaseFilename=GuildIdleManager-{#StableVersion}-stable-Setup
SetupLogging=yes
SetupMutex={#StableAppId}.setup
Uninstallable=IsFreshInstall
CreateUninstallRegKey=IsFreshInstall
RestartApplications=no
CloseApplications=yes
CloseApplicationsFilter=GuildIdleManager.exe
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{code:RuntimeDestination}"; Flags: ignoreversion recursesubdirs createallsubdirs uninsneveruninstall
Source: "{#MarkerFile}"; DestDir: "{app}"; DestName: ".gim-desktop-install.json"; Check: IsFreshInstall
#ifdef StableSwapExecutor
Source: "{#StableSwapExecutor}"; DestName: "GimStableSwap.exe"; Flags: dontcopy
Source: "{#StableSwapExecutor}"; DestDir: "{app}"; DestName: "GimStableSwap.exe"; Check: IsFreshInstall
#endif
#ifdef StableRuntimeInventory
Source: "{#StableRuntimeInventory}"; DestDir: "{app}"; DestName: "runtime-inventory.json"; Flags: uninsneveruninstall; Check: IsFreshInstall
#endif
#ifdef WebView2Bootstrapper
Source: "{#WebView2Bootstrapper}"; DestName: "MicrosoftEdgeWebview2Setup.exe"; Flags: dontcopy
#endif

[Icons]
Name: "{userdesktop}\Guild Idle Manager stable"; Filename: "{app}\runtime\GuildIdleManager.exe"; WorkingDir: "{app}\runtime"; Check: IsFreshInstall
Name: "{userprograms}\Guild Idle Manager stable"; Filename: "{app}\runtime\GuildIdleManager.exe"; WorkingDir: "{app}\runtime"; Check: IsFreshInstall

[Code]
const
  StableMarker = '{"product":"org.guildidlemanager.desktop","channel":"stable","version":"{#StableVersion}"}';
  FileAttributeReparsePoint = $400;
  FileAttributeDirectory = $10;
  MissingAttributes = $FFFFFFFF;

var
  HandoffResult: String;



  IsUpgrade: Boolean;
  SwapFailed: Boolean;

function IsFreshInstall: Boolean;
begin
  Result := not IsUpgrade;
end;

function RuntimeDestination(Param: String): String;
begin
  if IsUpgrade then
    Result := ExpandConstant('{tmp}\stable-payload')
  else
    Result := ExpandConstant('{app}\runtime');
end;

function GetFileAttributes(Path: String): Cardinal;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function HasWebView2(Root: Integer): Boolean;
var
  Keys: TArrayOfString;
  Key, Name, Version: String;
  I: Integer;
begin
  Result := False;
  if not RegGetSubkeyNames(Root, 'SOFTWARE\Microsoft\EdgeUpdate\Clients', Keys) then
    Exit;
  for I := 0 to GetArrayLength(Keys) - 1 do
  begin
    Key := 'SOFTWARE\Microsoft\EdgeUpdate\Clients\' + Keys[I];
    if RegQueryStringValue(Root, Key, 'name', Name) and
      (Pos('webview2', Lowercase(Name)) > 0) and
      RegQueryStringValue(Root, Key, 'pv', Version) and
      (Version <> '') and (Version <> '0.0.0.0') then
    begin
      Result := True;
      Exit;
    end;
  end;
end;

function InstallPathAllowed: Boolean;
var
  Path, Parent: String;
  Attributes: Cardinal;
begin
  Path := ExpandConstant('{app}');
  Result := False;
  if CompareText(Path, ExpandConstant('{localappdata}\Programs\GuildIdleManagerStable')) <> 0 then
    Exit;
  while Path <> '' do
  begin
    Attributes := GetFileAttributes(Path);
    if (Attributes <> MissingAttributes) and ((Attributes and FileAttributeReparsePoint) <> 0) then
      Exit;
    Parent := ExtractFileDir(Path);
    if Parent = Path then
      Break;
    Path := Parent;
  end;
  Result := True;
end;

function SafeInstalledTree(const Directory: String): Boolean;
var
  Entry: TFindRec;
  Child: String;
  Attributes: Cardinal;
begin
  Result := False;
  Attributes := GetFileAttributes(Directory);
  if (Attributes = MissingAttributes) or
     ((Attributes and FileAttributeDirectory) = 0) or
     ((Attributes and FileAttributeReparsePoint) <> 0) then
    Exit;
  if not FindFirst(AddBackslash(Directory) + '*', Entry) then
    Exit;
  try
    repeat
      if (Entry.Name <> '.') and (Entry.Name <> '..') then
      begin
        if (Entry.Attributes and FileAttributeReparsePoint) <> 0 then
          Exit;
        if (Entry.Attributes and FileAttributeDirectory) <> 0 then
        begin
          Child := AddBackslash(Directory) + Entry.Name;
          if not SafeInstalledTree(Child) then
            Exit;
        end;
      end;
    until not FindNext(Entry);
    Result := True;
  finally
    FindClose(Entry);
  end;
end;

function InitializeUninstall: Boolean;
var
  MarkerPath, Prefix, Version: String;
  Marker: AnsiString;
  Parts: TArrayOfString;
  I, Number: Integer;
begin
  Result := False;
  if InstallPathAllowed and SafeInstalledTree(ExpandConstant('{app}')) then
  begin
    MarkerPath := ExpandConstant('{app}\.gim-desktop-install.json');
    if LoadStringFromFile(MarkerPath, Marker) then
    begin
      Prefix := '{"product":"org.guildidlemanager.desktop","channel":"stable","version":"';
      if (Copy(Marker, 1, Length(Prefix)) = Prefix) and
         (Copy(Marker, Length(Marker) - 1, 2) = '"}') then
      begin
        Version := Copy(Marker, Length(Prefix) + 1, Length(Marker) - Length(Prefix) - 2);
        Parts := StringSplit(Version, ['.'], stAll);
        Result := GetArrayLength(Parts) = 3;
        if Result then
          for I := 0 to 2 do
          begin
            Number := StrToIntDef(Parts[I], -1);
            if (Number < 0) or (IntToStr(Number) <> Parts[I]) then
              Result := False;
          end;
      end;
    end;
  end;
  Result := Result and (GetFileAttributes(ExpandConstant('{app}\runtime-upgrade.identity.json')) = MissingAttributes);
  if not Result then
    MsgBox('A desinstalação foi recusada porque o destino, os arquivos ou a identidade stable não puderam ser confirmados.', mbError, MB_OK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Runtime, LockPath: String;
  LockContents: AnsiString;
#ifdef StableSwapExecutor
  ExitCode: Integer;
#endif
begin
#ifdef StableSwapExecutor
  if CurUninstallStep = usUninstall then
  begin
    if not InstallPathAllowed or not SafeInstalledTree(ExpandConstant('{app}')) or
       not Exec(ExpandConstant('{app}\GimStableSwap.exe'), '--uninstall --app-id {#StableAppId}',
         ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ExitCode) or (ExitCode <> 0) then
      RaiseException('Não foi possível verificar e remover os arquivos conhecidos do runtime stable.');
  end;
#endif
  if CurUninstallStep = usPostUninstall then
  begin
    Runtime := ExpandConstant('{app}\runtime');
    LockPath := ExpandConstant('{app}\.runtime-upgrade.lock');
    if InstallPathAllowed and (GetFileAttributes(LockPath) <> MissingAttributes) and
       ((GetFileAttributes(LockPath) and FileAttributeReparsePoint) = 0) and
       LoadStringFromFile(LockPath, LockContents) and (LockContents = '') then
      DeleteFile(LockPath);
    RemoveDir(Runtime);
    RemoveDir(ExpandConstant('{app}'));
  end;
end;

function InitializeSetup: Boolean;
var
  ExpectedProfile, ResultName, SourceDirectory: String;
begin
  Result := False;
  if WizardSilent then
    Exit;
  IsUpgrade := GetFileAttributes(ExpandConstant('{localappdata}\Programs\GuildIdleManagerStable')) <> MissingAttributes;
  HandoffResult := GetEnv('GIM_SETUP_RESULT');
  ExpectedProfile := GetEnv('GIM_SETUP_EXPECTED_LOCALAPPDATA');
  if (HandoffResult <> '') or (ExpectedProfile <> '') then
  begin
    SourceDirectory := ExtractFileDir(ExpandConstant('{srcexe}'));
    ResultName := ExtractFileName(HandoffResult);
    if (ExpectedProfile = '') or
       (CompareText(ExpectedProfile, ExpandConstant('{localappdata}')) <> 0) or
       (CompareText(ExtractFileDir(HandoffResult), SourceDirectory) <> 0) or
       (CompareText(ExpandFileName(HandoffResult), HandoffResult) <> 0) or
       (Pos('.setup-result-', ResultName) <> 1) or
       (ExtractFileExt(ResultName) <> '.txt') or
       (GetFileAttributes(HandoffResult) <> MissingAttributes) then
      Exit;
  end;
  Result := True;
end;

function WebView2Installed: Boolean;
begin
  Result := HasWebView2(HKLM32) or HasWebView2(HKLM64) or HasWebView2(HKCU);
end;

function ResolveWebView2: String;
#ifdef WebView2Bootstrapper
var
  Bootstrapper: String;
  ExitCode: Integer;
#endif
begin
  Result := '';
  if WebView2Installed then
    Exit;
  Result := 'O Microsoft Edge WebView2 Runtime é necessário. Instale-o pelo site oficial da Microsoft e tente novamente.';
#ifdef WebView2Bootstrapper
  if MsgBox('O WebView2 Runtime não está instalado. Deseja abrir o instalador oficial da Microsoft agora? Ele usará a internet para baixar o Runtime. O jogo só será instalado depois que o WebView2 estiver disponível.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then
    Exit;
  try
    ExtractTemporaryFile('MicrosoftEdgeWebview2Setup.exe');
    Bootstrapper := ExpandConstant('{tmp}\MicrosoftEdgeWebview2Setup.exe');
    if CompareText(GetSHA256OfFile(Bootstrapper), '73A3C800E8F46029116BEBD78E617A8036510FADB4D09F0285535B6B009EBCAC') <> 0 then
    begin
      Result := 'Não foi possível confirmar a integridade do instalador do WebView2. Nenhum instalador foi executado.';
      Exit;
    end;
    if not Exec(Bootstrapper, '', ExpandConstant('{tmp}'), SW_SHOWNORMAL, ewWaitUntilTerminated, ExitCode) then
    begin
      Result := 'Não foi possível abrir o instalador do WebView2. Instale o Runtime pelo site oficial da Microsoft e tente novamente.';
      Exit;
    end;
    if WebView2Installed then
      Result := '';
  except
    Result := 'Não foi possível preparar o instalador do WebView2. Instale o Runtime pelo site oficial da Microsoft e tente novamente.';
  end;
#endif
end;

function IsOlderManagedStableTree(const Directory: String): Boolean;
var
  Marker: AnsiString;
  Prefix, OldVersion: String;
  OldMajor, OldMinor, OldPatch, NewMajor, NewMinor, NewPatch: Integer;
  Parts: TArrayOfString;
begin
  Result := False;
  if not SafeInstalledTree(Directory) then
    Exit;
  if not FileExists(AddBackslash(Directory) + 'runtime\GuildIdleManager.exe') or
     not FileExists(AddBackslash(Directory) + 'unins000.exe') then
    Exit;
  if not LoadStringFromFile(AddBackslash(Directory) + '.gim-desktop-install.json', Marker) then
    Exit;
  Prefix := '{"product":"org.guildidlemanager.desktop","channel":"stable","version":"';
  if (Copy(Marker, 1, Length(Prefix)) <> Prefix) or
     (Copy(Marker, Length(Marker) - 1, 2) <> '"}') then
    Exit;
  OldVersion := Copy(Marker, Length(Prefix) + 1, Length(Marker) - Length(Prefix) - 2);
  Parts := StringSplit(OldVersion, ['.'], stAll);
  if GetArrayLength(Parts) <> 3 then
    Exit;
  OldMajor := StrToIntDef(Parts[0], -1);
  OldMinor := StrToIntDef(Parts[1], -1);
  OldPatch := StrToIntDef(Parts[2], -1);
  if (OldMajor < 0) or (OldMinor < 0) or (OldPatch < 0) or
     (OldVersion <> IntToStr(OldMajor) + '.' + IntToStr(OldMinor) + '.' + IntToStr(OldPatch)) then
    Exit;
  Parts := StringSplit('{#StableVersion}', ['.'], stAll);
  if GetArrayLength(Parts) <> 3 then
    Exit;
  NewMajor := StrToIntDef(Parts[0], -1);
  NewMinor := StrToIntDef(Parts[1], -1);
  NewPatch := StrToIntDef(Parts[2], -1);
  if (NewMajor < 0) or (NewMinor < 0) or (NewPatch < 0) then
    Exit;
  Result := (OldMajor < NewMajor) or
    ((OldMajor = NewMajor) and ((OldMinor < NewMinor) or
    ((OldMinor = NewMinor) and (OldPatch < NewPatch))));
  if (OldVersion = '{#StableVersion}') and
     (GetFileAttributes(AddBackslash(Directory) + 'runtime-upgrade.identity.json') <> MissingAttributes) then
    Result := True;
end;

function IsOlderManagedStable: Boolean;
begin
  Result := IsOlderManagedStableTree(ExpandConstant('{app}'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  AppPath: String;
begin
  AppPath := ExpandConstant('{app}');
  if not InstallPathAllowed then
  begin
    Result := 'O destino da instalação é inválido ou está redirecionado.';
    Exit;
  end;
  if FileExists(AddBackslash(AppPath) + 'GuildIdleManager.exe') then
  begin
    Result := 'Desinstale a versão stable local anterior pelo desinstalador nativo antes de continuar. As campanhas serão preservadas.';
    Exit;
  end;
  if (GetFileAttributes(AppPath) <> MissingAttributes) <> IsUpgrade then
  begin
    Result := 'O destino mudou desde a abertura do assistente. Feche e abra novamente.';
    Exit;
  end;
  if GetFileAttributes(AppPath + '.upgrade-backup') <> MissingAttributes then
  begin
    Result := 'Existe uma atualização de layout anterior pendente.';
    Exit;
  end;
  if IsUpgrade then
  begin
#if defined(StableSwapExecutor) && defined(StableSwapFingerprint)
    if not IsOlderManagedStable then
    begin
      Result := 'O destino não é uma instalação stable compatível de versão anterior.';
      Exit;
    end;
#else
    Result := 'A atualização transacional não está disponível neste candidato.';
    Exit;
#endif
  end
  else if HandoffResult <> '' then
  begin
    Result := 'A instalação stable a atualizar não foi encontrada.';
    Exit;
  end;
  Result := ResolveWebView2;
  if Result <> '' then
    Exit;
  if not InstallPathAllowed or
     ((GetFileAttributes(AppPath) <> MissingAttributes) <> IsUpgrade) or
     (IsUpgrade and not IsOlderManagedStable) or
     (GetFileAttributes(AppPath + '.upgrade-backup') <> MissingAttributes) then
    Result := 'O destino mudou durante a verificação de requisitos.';
end;
procedure CurStepChanged(CurStep: TSetupStep);
#if defined(StableSwapExecutor) && defined(StableSwapFingerprint)
var
  ExitCode: Integer;
#endif
begin
#if defined(StableSwapExecutor) && defined(StableSwapFingerprint)
  if IsUpgrade then
  begin
    if CurStep = ssPostInstall then
    begin
      ExtractTemporaryFile('GimStableSwap.exe');
      if not Exec(ExpandConstant('{tmp}\GimStableSwap.exe'),
        '--version {#StableVersion} --fingerprint {#StableSwapFingerprint} --app-id {#StableAppId} --payload "' +
        RuntimeDestination('') + '"', ExpandConstant('{tmp}'), SW_HIDE,
        ewWaitUntilTerminated, ExitCode) or (ExitCode <> 0) then
      begin
        SwapFailed := True;
        Log('A troca do runtime stable não foi confirmada.');
      end;
    end;
    Exit;
  end;
#endif
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := 0;
  if SwapFailed then
    Result := 1;
end;

function UpdateReadyMemo(Space, NewLine, MemoUserInfoInfo, MemoDirInfo, MemoTypeInfo,
  MemoComponentsInfo, MemoGroupInfo, MemoTasksInfo: String): String;
begin
  Result := 'Aplicativo: ' + ExpandConstant('{app}') + NewLine +
    'Campanhas e dados: ' + ExpandConstant('{localappdata}\GuildIdleManagerStable') + NewLine +
    'Atalhos: Área de Trabalho e menu Iniciar.' + NewLine +
    'Requisito: Microsoft Edge WebView2 Runtime.' + NewLine +
    'A desinstalação preserva as campanhas.';
end;
