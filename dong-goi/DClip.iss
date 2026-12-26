; Bộ cài DClip (Inno Setup 6). Do dong-goi/build_setup.py gọi, kèm /DAppVersion /DSourceDir /DOutputDir.
; AppId giữ nguyên qua mọi phiên bản: cài bản mới đè lên bản cũ, giữ config.yaml, .env và dữ liệu
; (bộ cài không chép các file đó). Cài riêng cho người dùng, không cần quyền admin.
; Tham số để thử: /DATADIR="..." chọn thư mục dữ liệu, /NOSHORTCUTS=1 không tạo lối tắt.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6E0B7C1F-54D3-4B0E-9C55-2F1D8A7730DC}
AppName=DClip
AppVersion={#AppVersion}
AppVerName=DClip {#AppVersion}
AppPublisher=DClip
DefaultDirName={autopf}\DClip
DisableProgramGroupPage=yes
DisableDirPage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=DClip-Setup-{#AppVersion}
VersionInfoVersion={#AppVersion}
VersionInfoProductName=DClip
SetupIconFile={#SourceDir}\dclip.ico
UninstallDisplayIcon={app}\dclip.ico
UninstallDisplayName=DClip
WizardStyle=modern
Compression=lzma2/normal
SolidCompression=yes
LZMANumBlockThreads=4
CloseApplications=force
RestartApplications=no

[Messages]
SetupWindowTitle=Cài đặt %1
WizardSelectDir=Chọn thư mục cài
SelectDirDesc=Cài [name] vào đâu?
SelectDirLabel3=[name] sẽ được cài vào thư mục dưới đây. DClip lưu cài đặt và khoá trong chính thư mục này, nên chọn nơi bạn có quyền ghi (để nguyên là được).
SelectDirBrowseLabel=Bấm Tiếp để cài. Muốn chọn thư mục khác thì bấm Chọn...
DiskSpaceGBLabel=Cần ít nhất [gb] GB trống trên ổ đĩa.
WizardSelectTasks=Tuỳ chọn thêm
SelectTasksDesc=Bộ cài làm thêm việc gì?
SelectTasksLabel2=Chọn các việc bộ cài làm thêm khi cài [name], rồi bấm Tiếp.
WizardReady=Sẵn sàng cài
ReadyLabel1=Bộ cài đã sẵn sàng cài [name] lên máy.
ReadyLabel2a=Bấm Cài đặt để bắt đầu, hoặc Quay lại để xem lại lựa chọn.
ReadyMemoDir=Thư mục cài:
ReadyMemoTasks=Việc làm thêm:
WizardPreparing=Chuẩn bị cài
PreparingDesc=Bộ cài đang chuẩn bị cài [name].
ApplicationsFound2=DClip đang mở và phải tắt để cài tiếp. Việc đang chạy sẽ bị ngắt.
CloseApplications=&Tự tắt DClip
DontCloseApplications=&Không tắt
WizardInstalling=Đang cài
InstallingLabel=Chờ một chút, bộ cài đang chép [name] lên máy.
StatusExtractFiles=Đang giải nén...
FinishedHeadingLabel=Đã cài xong [name]
FinishedLabel=[name] đã được cài. Mở app bằng biểu tượng DClip trên Desktop hoặc trong menu Start. Lần đầu mở, vào Cài đặt, xem mục Kiểm tra máy.
ClickFinish=Bấm Xong để đóng bộ cài.
ButtonBack=< &Quay lại
ButtonNext=&Tiếp >
ButtonInstall=&Cài đặt
ButtonCancel=Huỷ
ButtonYes=&Có
ButtonNo=&Không
ButtonFinish=&Xong
ButtonBrowse=&Chọn...
ButtonWizardBrowse=&Chọn...
ExitSetupTitle=Thoát bộ cài
ExitSetupMessage=Chưa cài xong. Thoát bây giờ thì DClip chưa được cài.%n%nThoát bộ cài?
ConfirmUninstall=Gỡ %1 khỏi máy này?%n%nKênh, video, cài đặt và khoá đã lưu được giữ lại.
AdditionalIcons=Biểu tượng:
CreateDesktopIcon=Tạo biểu tượng DClip trên &Desktop
LaunchProgram=Mở %1 ngay

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Check: WantShortcuts
Name: "skills"; Description: "Chép bộ skill YouTube (viết kịch bản, tiêu đề, cắt dựng…) cho &Claude và Antigravity"; GroupDescription: "Skill cho AI:"

[InstallDelete]
Type: filesandordirs; Name: "{app}\skill"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\tools"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
; Skill: chép vào chỗ Claude và Antigravity tự tìm, không đè skill máy này đã có, gỡ DClip vẫn giữ.
Source: "{#SourceDir}\skill\*"; DestDir: "{%USERPROFILE}\.claude\skills"; Flags: onlyifdoesntexist recursesubdirs createallsubdirs uninsneveruninstall; Tasks: skills
Source: "{#SourceDir}\skill\*"; DestDir: "{%USERPROFILE}\.gemini\config\skills"; Flags: onlyifdoesntexist recursesubdirs createallsubdirs uninsneveruninstall; Tasks: skills
; Thư mục "kenh" nằm cạnh file Setup (nếu có): chép vào thư mục dữ liệu, chỉ khi cài mới và máy chưa có kênh nào.
Source: "{src}\kenh\*"; DestDir: "{code:ChannelsDir}"; Flags: external recursesubdirs createallsubdirs skipifsourcedoesntexist ignoreversion uninsneveruninstall; Check: WantChannels

[Icons]
Name: "{autoprograms}\DClip"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m dclip app --root ""{app}"""; WorkingDir: "{app}"; IconFilename: "{app}\dclip.ico"; Check: WantShortcuts
Name: "{autoprograms}\Hướng dẫn cài DClip"; Filename: "{app}\Huong-dan-cai-dat.html"; Check: WantShortcuts
Name: "{autodesktop}\DClip"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m dclip app --root ""{app}"""; WorkingDir: "{app}"; IconFilename: "{app}\dclip.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m dclip app --root ""{app}"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,DClip}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{app}\skill"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\tools"

[Code]
var
  DataPage: TInputDirWizardPage;
  ChannelsDecided, ChannelsWanted: Boolean;

function GetDriveType(Root: String): Cardinal;
  external 'GetDriveTypeW@kernel32.dll stdcall';

function WantShortcuts: Boolean;
begin
  Result := ExpandConstant('{param:NOSHORTCUTS|0}') <> '1';
end;

{ Ổ cứng nhiều chỗ trống nhất; là ổ C thì để trong thư mục người dùng (gốc ổ C có máy không cho ghi). }
function DefaultDataDir: String;
var
  I: Integer;
  Root, Best: String;
  Free, Total, Most: Int64;
begin
  Most := 0;
  Best := 'C:\';
  for I := Ord('C') to Ord('Z') do
  begin
    Root := Chr(I) + ':\';
    if (GetDriveType(Root) = 3) and GetSpaceOnDisk64(Root, Free, Total) and (Free > Most) then
    begin
      Most := Free;
      Best := Root;
    end;
  end;
  if Best = 'C:\' then
    Result := ExpandConstant('{%USERPROFILE}\DClip-data')
  else
    Result := Best + 'DClip-data';
end;

procedure InitializeWizard;
begin
  DataPage := CreateInputDirPage(wpSelectDir, 'Thư mục dữ liệu',
    'DClip để kênh, video và clip ở đâu?',
    'Clip và video nặng, nên chọn ổ còn nhiều chỗ trống. Sau này đổi được ở trang Cài đặt.', False, '');
  DataPage.Add('');
  DataPage.Values[0] := ExpandConstant('{param:DATADIR|}');
  if DataPage.Values[0] = '' then
    DataPage.Values[0] := DefaultDataDir;
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  { Cài đè: giữ thư mục dữ liệu đang dùng. }
  Result := (PageID = DataPage.ID) and FileExists(AddBackslash(WizardDirValue) + 'config.yaml');
end;

function ChannelsDir(Param: String): String;
begin
  Result := AddBackslash(DataPage.Values[0]) + 'kenh';
end;

{ Chốt một lần lúc bắt đầu chép: file đầu tiên chép xong thì thư mục đã có rồi. }
function WantChannels: Boolean;
begin
  if not ChannelsDecided then
    ChannelsWanted := not FileExists(AddBackslash(WizardDirValue) + 'config.yaml') and not DirExists(ChannelsDir(''));
  Result := ChannelsWanted;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Config, Dir: String;
  Lines: TArrayOfString;
begin
  if CurStep = ssInstall then
  begin
    WantChannels;
    ChannelsDecided := True;
  end;
  if CurStep <> ssPostInstall then
    Exit;
  Config := ExpandConstant('{app}\config.yaml');
  if FileExists(Config) then
    Exit;
  Dir := DataPage.Values[0];
  StringChangeEx(Dir, '\', '/', True);
  StringChangeEx(Dir, #39, #39#39, True);
  SetArrayLength(Lines, 1);
  Lines[0] := 'data_dir: ' + #39 + Dir + #39;
  if not SaveStringsToUTF8FileWithoutBOM(Config, Lines, False) then
    MsgBox('Không ghi được ' + Config + '. Vào Cài đặt trong DClip để chọn thư mục dữ liệu.', mbError, MB_OK);
end;
