const esbuild = require('esbuild');
const path = require('path');

module.exports = (on, config) => {
  on('file:preprocessor', async (file) => {
    await esbuild.build({
      entryPoints: [file.filePath],
      outfile: file.outputPath,
      bundle: true,
      format: 'cjs',
      platform: 'browser',
      sourcemap: true,
      logLevel: 'silent',
      define: {
        __filename: JSON.stringify(file.filePath),
        __dirname: JSON.stringify(path.dirname(file.filePath)),
      },
    });
    return file.outputPath;
  });
  return config;
};
