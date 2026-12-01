/* Derived from TrueCrypt 7.1a; see License.txt. */
#ifndef TC_HEADER_Main_AppMain
#define TC_HEADER_Main_AppMain
#include "Main.h"
#include "UserInterface.h"
#include "UserInterfaceType.h"
namespace VeraCrypt
{
	class Application
	{
	public:
		static wxAppConsole* CreateConsoleApp ();
		static FilePath GetConfigFilePath (const wxString &configFileName, bool createConfigDir = false);
		static DirectoryPath GetExecutableDirectory ();
		static FilePath GetExecutablePath ();
		static int GetExitCode () { return ExitCode; }
		static wstring GetName () { return L"CipherExt"; }
		static UserInterface *GetUserInterface () { return mUserInterface; }
		static UserInterfaceType::Enum GetUserInterfaceType () { return mUserInterfaceType; }
		static void Initialize (UserInterfaceType::Enum type);
		static void SetExitCode (int code) { ExitCode = code; }
	protected:
		static int ExitCode;
		static UserInterface *mUserInterface;
		static UserInterfaceType::Enum mUserInterfaceType;
	};
}
#endif
