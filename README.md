# India stocks and ETF data
1. Create a PUBLIC GitHub repository and upload all these files, keeping the folders.
2. Settings > Actions > General > Workflow permissions: "Read and write permissions".
3. Actions tab > Update market data > Run workflow.
4. In index.html set REPO to "username/repository".
5. Upload only index.html to Hostinger's public_html folder.

If `.github` is skipped on upload, use Add file > Create new file, name it
`.github/workflows/update.yml` and paste the contents.

Runs weekdays at 7 PM and 10 PM IST. Company info fills in 250 per run.
For personal use; check NSE/BSE data terms before publishing the site.
