#ifndef PayloadDir
  #error PayloadDir is required
#endif
#ifndef CandidateOutput
  #error CandidateOutput is required
#endif
#ifndef MarkerFile
  #error MarkerFile is required
#endif

[Setup]
AppId=org.guildidlemanager.stable
AppName=Guild Idle Manager
AppVersion=1.0.0
DefaultDirName={localappdata}\Programs\GuildIdleManagerStable
DisableDirPage=yes
UsePreviousAppDir=no
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#CandidateOutput}
OutputBaseFilename=GuildIdleManager-1.0.0-stable-Setup
SetupLogging=yes
RestartApplications=no
CloseApplications=yes
CloseApplicationsFilter=GuildIdleManager.exe
Compression=lzma2
SolidCompression=yes

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#MarkerFile}"; DestDir: "{app}"; DestName: ".gim-desktop-install.json"

[Icons]
Name: "{userdesktop}\Guild Idle Manager stable"; Filename: "{app}\GuildIdleManager.exe"; WorkingDir: "{app}"
Name: "{userprograms}\Guild Idle Manager stable"; Filename: "{app}\GuildIdleManager.exe"; WorkingDir: "{app}"

[Code]
const
  FileAttributeReparsePoint = $400;
  MissingAttributes = $FFFFFFFF;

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

function InitializeSetup: Boolean;
begin
  Result := not WizardSilent;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not InstallPathAllowed then
    Result := 'O destino da instalação é inválido ou está redirecionado.'
  else if DirExists(ExpandConstant('{app}')) then
    Result := 'Já existe uma pasta de instalação stable. Desinstale a versão anterior antes de continuar.'
  else if not (HasWebView2(HKLM32) or HasWebView2(HKLM64) or HasWebView2(HKCU)) then
    Result := 'Instale manualmente o Microsoft Edge WebView2 Runtime e execute este Setup novamente.';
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
