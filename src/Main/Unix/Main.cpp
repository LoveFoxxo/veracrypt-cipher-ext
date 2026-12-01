/* CipherExt native non-interactive service used exclusively by the Tkinter UI. */
#include "System.h"
#include <sys/mman.h>
#include "Platform/Platform.h"
#include "Platform/SystemLog.h"
#include "Volume/EncryptionThreadPool.h"
#include "Core/Unix/CoreService.h"
#include "Core/Unix/UnixUser.h"
#include "Crypto/cpu.h"
#include "Main/Application.h"
#include "Main/Main.h"
#include "Main/UserInterface.h"
using namespace VeraCrypt;
int main (int argc, char **argv)
{
#ifdef TC_LINUX
	if (argc > 1 && strcmp (argv[1], TC_REQUESTER_HELPER_CMDLINE_OPTION) == 0)
		return argc == 3 ? File::RunRequesterHelperService (argv[2]) : 1;
#endif
	try
	{
#ifdef CRYPTOPP_CPUID_AVAILABLE
		DetectX86Features ();
#endif
#if CRYPTOPP_BOOL_ARMV8
		DetectArmFeatures();
#endif
		string path = "/usr/sbin:/sbin:/usr/bin:/bin";
		char *current = getenv ("PATH");
		if (current) { path += ":"; path += current; }
		setenv ("PATH", path.c_str(), 1);
		if (argc > 1 && (strcmp (argv[1], TC_CORE_SERVICE_CMDLINE_OPTION) == 0 || strcmp (argv[1], TC_CORE_SERVICE_NO_FORK_CMDLINE_OPTION) == 0))
		{
			bool forkProcess = strcmp (argv[1], TC_CORE_SERVICE_CMDLINE_OPTION) == 0;
			if (!forkProcess) setenv (TC_DOAS_CORE_SERVICE_ENV, "1", 1);
			CoreService::ProcessElevatedRequests (forkProcess);
			return 0;
		}
		CoreService::Start();
		finally_do ({ CoreService::Stop(); });
		EncryptionThreadPool::Start();
		finally_do ({ EncryptionThreadPool::Stop(); });
		Application::Initialize (UserInterfaceType::Text);
		Application::SetExitCode (1);
		if (::wxEntry (argc, argv) == 0) Application::SetExitCode (0);
	}
	catch (ErrorMessage &e) { wcerr << wstring (e) << endl; }
	catch (SystemException &e) { wcerr << e.what() << endl << e.SystemText() << endl; }
	catch (exception &e) { cerr << StringConverter::GetTypeName (typeid (e)) << endl << e.what() << endl; }
	return Application::GetExitCode();
}
