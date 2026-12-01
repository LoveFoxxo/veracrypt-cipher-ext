# CipherExt non-interactive native backend. The only GUI is src/Tkinter.
OBJS :=
OBJS += Application.o
OBJS += CommandLineInterface.o
OBJS += FavoriteVolume.o
OBJS += LanguageStrings.o
OBJS += StringFormatter.o
OBJS += TextUserInterface.o
OBJS += UserInterface.o
OBJS += UserPreferences.o
OBJS += Xml.o
OBJS += Unix/Main.o
OBJS += Resources.o

ifndef DISABLE_PRECOMPILED_HEADERS
PCH := SystemPrecompiled.h.gch
endif

RESOURCES := ../License.txt.h ../Common/Language.xml.h
CXXFLAGS += -I$(BASE_DIR)/Main -DTC_NO_GUI -DwxUSE_GUI=0
WX_CONFIG_LIBS := base

ifeq "$(TC_BUILD_CONFIG)" "Release"
CXXFLAGS += $(shell $(WX_CONFIG) $(WX_CONFIG_ARGS) --cxxflags)
WX_LIBS = $(shell $(WX_CONFIG) $(WX_CONFIG_ARGS) --libs base)
else
CXXFLAGS += $(shell $(WX_CONFIG) --debug $(WX_CONFIG_ARGS) --cxxflags)
WX_LIBS = $(shell $(WX_CONFIG) --debug $(WX_CONFIG_ARGS) --libs base)
endif

FUSE_LIBS = $(shell $(PKG_CONFIG) $(VC_FUSE_PACKAGE) --libs)
HASH_CHAR := \#
export TC_VERSION := $(shell awk -F '"' '/^[[:space:]]*$(HASH_CHAR)define[[:space:]]+VERSION_STRING[[:space:]]*"/ { print $$2; exit }' ../Common/Tcdefs.h)

$(APPNAME): $(LIBS) $(OBJS)
	@echo Linking $@
	$(CXX) -o $(APPNAME) $(OBJS) $(LIBS) $(FUSE_LIBS) $(WX_LIBS) $(LFLAGS)
ifeq "$(TC_BUILD_CONFIG)" "Release"
ifndef NOSTRIP
	strip --enable-deterministic-archives $(APPNAME)
endif
ifndef NOTEST
	./$(APPNAME) --text --test >/dev/null || exit 1
endif
endif

.PHONY: install-tkinter
install-tkinter:
	mkdir -p "$(DESTDIR)/usr/lib/cipherext" "$(DESTDIR)/usr/bin"
	cp -R $(BASE_DIR)/Tkinter/cipherext "$(DESTDIR)/usr/lib/cipherext/"
	cp $(BASE_DIR)/Main/$(APPNAME) "$(DESTDIR)/usr/lib/cipherext/cipherext-core"
	echo '#!/bin/sh' > "$(DESTDIR)/usr/bin/cipherext"
	echo 'CIPHEREXT_CORE="$${CIPHEREXT_CORE:-/usr/lib/cipherext/cipherext-core}" PYTHONPATH="/usr/lib/cipherext$${PYTHONPATH:+:$$PYTHONPATH}" exec python3 -m cipherext "$$@"' >> "$(DESTDIR)/usr/bin/cipherext"
	chmod 755 "$(DESTDIR)/usr/bin/cipherext" "$(DESTDIR)/usr/lib/cipherext/cipherext-core"

$(OBJS): $(PCH)
Resources.o: $(RESOURCES)
LanguageStrings.o: $(RESOURCES)
include $(BUILD_INC)/Makefile.inc
