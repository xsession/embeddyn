const { existsSync } = require('node:fs');
const path = require('node:path');

const backendDir = '../../dist/embeddyn-studio-backend';

module.exports = {
  appId: 'org.embeddyn.studio',
  directories: { output: '../../dist/electron' },
  files: ['main.cjs', 'package.json'],
  extraResources: [
    { from: backendDir, to: 'backend' },
    { from: '../../LICENSE', to: 'LICENSE-Embeddyn' },
  ],
  linux: { target: 'AppImage', category: 'Development', syncDesktopName: true },
  mac: { target: 'dmg', category: 'public.app-category.developer-tools' },
  win: { target: 'nsis' },
  beforePack: ({ electronPlatformName }) => {
    const name = electronPlatformName === 'win32' ? 'embeddyn-studio-backend.exe' : 'embeddyn-studio-backend';
    if (electronPlatformName !== process.platform || !existsSync(path.resolve(__dirname, backendDir, name))) {
      throw new Error(
        'Build the backend on the target OS first with python packaging/build_desktop.py --onedir --name embeddyn-studio-backend',
      );
    }
  },
};
