// electron-builder configuration of the embeddyn desktop app (the Lab in a window, its backend bundled).
// Build the backend first on the same OS:  python packaging/build_desktop.py --onedir --name embeddyn-studio-backend
// then:  npm --prefix packaging/electron run dist -- --linux deb   (or ./starter-electron.sh --packager)
const { existsSync } = require('node:fs');
const path = require('node:path');

const backendDir = '../../dist/embeddyn-studio-backend';

module.exports = {
  appId: 'org.embeddyn.studio',
  productName: 'Embeddyn',
  copyright: 'Copyright © Embeddyn contributors',
  artifactName: 'Embeddyn-${version}-${os}-${arch}.${ext}',
  directories: { output: '../../dist/electron', buildResources: '../icons' },
  files: ['main.cjs', 'preload.cjs', 'spelling.cjs', 'package.json'],
  extraResources: [
    { from: backendDir, to: 'backend' },
    { from: '../../LICENSE', to: 'LICENSE-Embeddyn' },
  ],
  linux: {
    target: ['AppImage', 'deb', 'rpm', 'tar.gz'],
    category: 'Development',
    executableName: 'embeddyn-desktop',
    icon: '../icons',
    synopsis: 'Mechatronic co-simulation and embedded emulation lab',
    description: 'embeddyn Lab: schematic editor, Renode/OpenOCD emulation, virtual instruments, RF/EMC, firmware '
      + 'analysis, component builder and pin configurator in one desktop window.',
    desktop: { entry: { StartupWMClass: 'embeddyn-desktop', Name: 'Embeddyn Lab' } },
  },
  deb: { depends: ['libgtk-3-0', 'libnss3', 'libxss1', 'libxtst6', 'xdg-utils', 'libatspi2.0-0', 'libuuid1', 'libgbm1', 'libasound2t64 | libasound2'] },
  rpm: { depends: ['gtk3', 'nss', 'libXScrnSaver', 'libXtst', 'xdg-utils', 'mesa-libgbm', 'alsa-lib'] },
  mac: { target: 'dmg', category: 'public.app-category.developer-tools', icon: '../icons/512x512.png' },
  win: { target: 'nsis', icon: '../icons/embeddyn.ico' },
  nsis: { oneClick: false, perMachine: false, allowToChangeInstallationDirectory: true, shortcutName: 'Embeddyn Lab' },
  beforePack: ({ electronPlatformName }) => {
    const name = electronPlatformName === 'win32' ? 'embeddyn-studio-backend.exe' : 'embeddyn-studio-backend';
    if (electronPlatformName !== process.platform || !existsSync(path.resolve(__dirname, backendDir, name))) {
      throw new Error(
        'Build the backend on the target OS first with python packaging/build_desktop.py --onedir --name embeddyn-studio-backend',
      );
    }
  },
};
