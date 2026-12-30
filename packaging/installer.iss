; Spotify Genre Searcher installer for Inno Setup 6.7.
; Run from the repo root after PyInstaller has written dist\Spotify Genre Searcher\:
;   ISCC.exe /DAppVersion=2.0.0 packaging\installer.iss
; The output goes to dist-installer\SpotifyGenreSearcher-Setup.exe.

#ifndef AppVersion
  #define AppVersion "2.0.0"
#endif
#define AppName "Spotify Genre Searcher"
#define AppExe "Spotify Genre Searcher.exe"

[Setup]
AppId={{BE14FB11-DE7F-4267-89F7-3EB21CE5C32B}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Aditya Jain
AppPublisherURL=https://github.com/adityajain13/spotify-genre-searcher
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=no
DisableWelcomePage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
Compression=lzma2/max
SolidCompression=yes
OutputDir=..\dist-installer
OutputBaseFilename=SpotifyGenreSearcher-Setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
WizardStyle=modern dark hidebevels
WizardBackColor=#121212
WizardImageFile=..\assets\wizard-side-1x.png,..\assets\wizard-side-2x.png
WizardSmallImageFile=..\assets\wizard-small-1x.png,..\assets\wizard-small-2x.png
WizardSizePercent=110

[Messages]
WelcomeLabel1=Welcome to Spotify Genre Searcher
WelcomeLabel2=This small tray app shows the genre of the Liked Songs you play on this PC.%n%nYou will need a Spotify Client ID. The next page shows how to get one.
FinishedHeadingLabel=Spotify Genre Searcher is ready
FinishedLabel=Play a liked song in the Spotify desktop app and its genre search will show up.
ConfirmUninstall=Remove Spotify Genre Searcher from this PC?
UninstalledAll=Spotify Genre Searcher has been removed.

[Tasks]
Name: "startup"; Description: "Start with Windows"
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\{#AppName}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Icons]
Name: "{userprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SpotifyGenreSearcher"; ValueData: """{app}\{#AppExe}"""; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\{#AppExe}"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent

[Code]
const
  MutexName = 'SpotifyGenreSearcher.SingleInstance';  // the app holds this while it runs
  RunKey = 'Software\Microsoft\Windows\CurrentVersion\Run';
  RunValueName = 'SpotifyGenreSearcher';
  SettingsSection = 'settings';
  RedirectUri = 'http://127.0.0.1:8888/callback';
  DashboardUrl = 'https://developer.spotify.com/dashboard';
  SpotifyGreen = $60D71E;  // #1ED760 written as a TColor (blue, green, red bytes)
  HintGrey = $E0E0E0;

var
  ClientIdPage: TInputQueryWizardPage;

// Value of a /NAME=value command line parameter, or '' when it is not given.
function ParamValue(const Name: String): String;
var
  I: Integer;
  Arg, Prefix: String;
begin
  Result := '';
  Prefix := '/' + Uppercase(Name) + '=';
  for I := 1 to ParamCount do
  begin
    Arg := ParamStr(I);
    if Uppercase(Copy(Arg, 1, Length(Prefix))) = Prefix then
    begin
      Result := Trim(Copy(Arg, Length(Prefix) + 1, Length(Arg)));
      Exit;
    end;
  end;
end;

// True when a bare /NAME switch is on the command line.
function HasSwitch(const Name: String): Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if Uppercase(ParamStr(I)) = '/' + Uppercase(Name) then
      Result := True;
end;

// Spotify Client IDs are 32 hexadecimal characters.
function IsValidClientId(const Id: String): Boolean;
var
  I: Integer;
  C: Char;
begin
  Result := Length(Id) = 32;
  if Result then
    for I := 1 to 32 do
    begin
      C := Id[I];
      if not (((C >= '0') and (C <= '9')) or ((C >= 'a') and (C <= 'f')) or ((C >= 'A') and (C <= 'F'))) then
      begin
        Result := False;
        Break;
      end;
    end;
end;

function DataDirPath: String;
begin
  Result := ExpandConstant('{localappdata}\SpotifyGenreSearcher');
end;

function SettingsPath: String;
begin
  Result := DataDirPath + '\settings.ini';
end;

// The dark style repaints all text in its own colour unless seFont is taken off the control.
procedure TintText(Control: TControl; TextFont: TFont; Color: TColor);
begin
  Control.StyleElements := Control.StyleElements - [seFont];
  TextFont.Color := Color;
end;

// Stops a running copy of the app so its files can be replaced or removed.
procedure StopRunningApp;
var
  ResultCode: Integer;
begin
  if CheckForMutexes(MutexName) then
  begin
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/IM "{#AppExe}" /F /T', '', SW_HIDE,
      ewWaitUntilTerminated, ResultCode);
    Sleep(800);
  end;
end;

procedure OpenDashboard(Sender: TObject);
var
  ErrorCode: Integer;
begin
  ShellExec('open', DashboardUrl, '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
end;

procedure InitializeWizard;
var
  Edit: TPasswordEdit;  // the type of every edit on an input query page
  Top: Integer;
  Line: TNewStaticText;
  Link: TNewStaticText;
  Redirect: TNewEdit;
begin
  TintText(WizardForm.WelcomeLabel1, WizardForm.WelcomeLabel1.Font, SpotifyGreen);
  TintText(WizardForm.FinishedHeadingLabel, WizardForm.FinishedHeadingLabel.Font, SpotifyGreen);
  TintText(WizardForm.PageNameLabel, WizardForm.PageNameLabel.Font, SpotifyGreen);

  ClientIdPage := CreateInputQueryPage(wpWelcome,
    'Spotify Client ID',
    'Paste the Client ID of your Spotify app.',
    'The Client ID is 32 letters and numbers. The installer keeps it in settings.ini in your app data folder.');
  ClientIdPage.Add('Client ID:', False);

  // Prefill from /CLIENTID= first, then from the settings.ini of an earlier install.
  ClientIdPage.Values[0] := ParamValue('CLIENTID');
  if ClientIdPage.Values[0] = '' then
    ClientIdPage.Values[0] := Trim(GetIniString(SettingsSection, 'client_id', '', SettingsPath));

  Edit := ClientIdPage.Edits[0];
  Top := Edit.Top + Edit.Height + ScaleY(14);

  Line := TNewStaticText.Create(ClientIdPage);
  Line.Parent := ClientIdPage.Surface;
  Line.Left := 0;
  Line.Top := Top;
  TintText(Line, Line.Font, HintGrey);
  Line.Caption := '1. Create an app at the Spotify developer dashboard and tick Web API.';
  Top := Top + ScaleY(20);

  Line := TNewStaticText.Create(ClientIdPage);
  Line.Parent := ClientIdPage.Surface;
  Line.Left := 0;
  Line.Top := Top;
  TintText(Line, Line.Font, HintGrey);
  Line.Caption := '2. Add the Redirect URI below to that app, exactly as shown.';
  Top := Top + ScaleY(20);

  Line := TNewStaticText.Create(ClientIdPage);
  Line.Parent := ClientIdPage.Surface;
  Line.Left := 0;
  Line.Top := Top;
  TintText(Line, Line.Font, HintGrey);
  Line.Caption := '3. Copy the Client ID from the app and paste it above.';
  Top := Top + ScaleY(26);

  Link := TNewStaticText.Create(ClientIdPage);
  Link.Parent := ClientIdPage.Surface;
  Link.Left := 0;
  Link.Top := Top;
  Link.Caption := 'Open the Spotify developer dashboard';
  TintText(Link, Link.Font, SpotifyGreen);
  Link.Font.Style := [fsUnderline];
  Link.Cursor := crHand;
  Link.OnClick := @OpenDashboard;
  Top := Top + ScaleY(30);

  Line := TNewStaticText.Create(ClientIdPage);
  Line.Parent := ClientIdPage.Surface;
  Line.Left := 0;
  Line.Top := Top;
  TintText(Line, Line.Font, HintGrey);
  Line.Caption := 'Redirect URI (select it and press Ctrl+C to copy):';
  Top := Top + ScaleY(20);

  Redirect := TNewEdit.Create(ClientIdPage);
  Redirect.Parent := ClientIdPage.Surface;
  Redirect.Left := 0;
  Redirect.Top := Top;
  Redirect.Width := ClientIdPage.Surface.Width;
  Redirect.ReadOnly := True;
  Redirect.Text := RedirectUri;
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = ClientIdPage.ID then
    if not IsValidClientId(Trim(ClientIdPage.Values[0])) then
    begin
      SuppressibleMsgBox('A Spotify Client ID is 32 letters and numbers, from 0 to 9 and a to f. ' +
        'Copy it again from your app on the Spotify developer dashboard.', mbError, MB_OK, IDOK);
      Result := False;
    end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Id: String;
begin
  Result := '';
  Id := ParamValue('CLIENTID');
  if (Id <> '') and not IsValidClientId(Id) then
    Result := 'The Client ID given with /CLIENTID= is not 32 letters and numbers.';
  if Result = '' then
    StopRunningApp;
end;

// Writes the Client ID and fills in the other settings the first time only.
procedure WriteSettings;
var
  Dir, Path, OldId, NewId: String;
begin
  Dir := DataDirPath;
  Path := SettingsPath;
  ForceDirectories(Dir);

  if WizardSilent then
    NewId := ParamValue('CLIENTID')
  else
    NewId := Trim(ClientIdPage.Values[0]);
  OldId := Lowercase(Trim(GetIniString(SettingsSection, 'client_id', '', Path)));

  if NewId <> '' then
  begin
    // The sign-in token belongs to the old Client ID, so it has to go when the ID changes.
    if Lowercase(NewId) <> OldId then
      DeleteFile(Dir + '\token.json');
    SetIniString(SettingsSection, 'client_id', NewId, Path);
  end;
  if GetIniString(SettingsSection, 'device_name', '#absent', Path) = '#absent' then
    SetIniString(SettingsSection, 'device_name', '', Path);
  if GetIniString(SettingsSection, 'open_in', '#absent', Path) = '#absent' then
    SetIniString(SettingsSection, 'open_in', 'window', Path);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    WriteSettings;
    // A reinstall that unticks "Start with Windows" must also remove the Run value.
    if not WizardIsTaskSelected('startup') then
      RegDeleteValue(HKEY_CURRENT_USER, RunKey, RunValueName);
  end;
end;

procedure InitializeUninstallProgressForm;
begin
  TintText(UninstallProgressForm.PageNameLabel, UninstallProgressForm.PageNameLabel.Font, SpotifyGreen);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Purge: Boolean;
begin
  case CurUninstallStep of
    usUninstall:
      begin
        StopRunningApp;
        RegDeleteValue(HKEY_CURRENT_USER, RunKey, RunValueName);
      end;
    usPostUninstall:
      if DirExists(DataDirPath) then
      begin
        Purge := HasSwitch('PURGE');
        if not Purge then
          Purge := SuppressibleMsgBox('Also delete your Client ID, sign-in and log?',
            mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES;
        if Purge then
          DelTree(DataDirPath, True, True, True);
      end;
  end;
end;
