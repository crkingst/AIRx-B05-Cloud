"""Pinned Omega source patch; keep the native unknown-source gate and confirmation."""
def apply_native_install(src):
    def edit(rel,old,new):
        p=src/rel
        s=p.read_text(encoding='utf-8')
        if s.count(old)!=1:
            raise ValueError('Unexpected pinned source: '+rel)
        p.write_text(s.replace(old,new),encoding='utf-8')
    edit('xbmc/addons/gui/GUIWindowAddonBrowser.h','static void InstallFromZip();',
         'static void InstallFromZip(const std::string& requestedPath = "");')
    edit('xbmc/addons/gui/GUIWindowAddonBrowser.cpp','void CGUIWindowAddonBrowser::InstallFromZip()',
         'void CGUIWindowAddonBrowser::InstallFromZip(const std::string& requestedPath)')
    edit('xbmc/addons/gui/GUIWindowAddonBrowser.cpp',
         '    // pop up filebrowser to grab an installed folder',
         '''    // AIRx: preserve the unknown-source gate and explicit native confirmation.
    if (!requestedPath.empty())
    {
      if (CGUIDialogYesNo::ShowAndGetInput(CVariant{"AIRx - Install ZIP"},
                                          CVariant{requestedPath},
                                          CVariant{"Only install code from a publisher you trust."},
                                          CVariant{""}))
        CAddonInstaller::GetInstance().InstallFromZip(requestedPath);
      return;
    }
    // pop up filebrowser to grab an installed folder''')
    edit('xbmc/interfaces/builtins/AddonBuiltins.cpp','  CGUIWindowAddonBrowser::InstallFromZip();',
         '  CGUIWindowAddonBrowser::InstallFromZip(params.empty() ? std::string{} : params[0]);')
    print('AIRx native InstallFromZip now honors a provided path.')
