/* CipherExt native backends expose text IPC only; graphical UI is Tkinter. */
#ifndef TC_HEADER_Main_UserInterfaceType
#define TC_HEADER_Main_UserInterfaceType
namespace VeraCrypt { struct UserInterfaceType { enum Enum { Unknown, Text }; }; }
#endif
