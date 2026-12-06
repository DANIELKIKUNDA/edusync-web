; One source, two editions (build.ps1 -Edition Staging|Production). Production trusts only https://app.myeducsync.com.
#ifdef Production
  #define Id "EduSyncPrintConnector"
  #define Name "EduSync Print Connector"
  #define Dir "EduSync Print Connector"
  #define Out "EduSync-Print-Setup"
#else
  #define Id "EduSyncPrintConnectorStaging"
  #define Name "EduSync Print Connector (staging)"
  #define Dir "EduSync Print Connector Staging"
  #define Out "EduSync-Print-Setup-Staging"
#endif

[Setup]
AppId={#Id}
AppMutex=Local\{#Id}
AppName={#Name}
AppVersion=0.1.0
AppPublisher=Volcano Tech
DefaultDirName={localappdata}\Programs\{#Dir}
DefaultGroupName={#Name}
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
OutputDir=dist
OutputBaseFilename={#Out}
WizardStyle=modern
UninstallDisplayIcon={app}\EduSyncPrintConnector.exe
#ifdef SignStaging
SignTool=edusync
SignedUninstaller=yes
#endif

[Files]
Source: "payload\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\server.mjs"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\{#Name}"; Filename: "{app}\EduSyncPrintConnector.exe"
Name: "{userstartup}\{#Name}"; Filename: "{app}\EduSyncPrintConnector.exe"

[Run]
Filename: "{app}\EduSyncPrintConnector.exe"; Description: "Ouvrir {#Name}"; Flags: nowait postinstall skipifsilent
