# IMF Datacenter quick start

Open a terminal in the repository root. Use Python 3.12 with Tkinter.

## Start the server

```sh
python -m pip install -r requirements.txt
python server.py
```

On first launch, choose a secretary password of at least eight characters. The terminal hides your keystrokes. Leave the server running.

## Sign in

Open another terminal in the same folder and run the following command.

```sh
python client.py
```

Sign in with the account ID `secretary` and your chosen password. Open **Agents** to create accounts. In **File vault**, select **New file** to type a document or import a UTF-8 text file. The original file stays unchanged.

## Try an agent account

Launch another client for each agent. Level 1 grants access to personnel files, level 2 adds biological research files, and level 3 adds nuclear files. Agents can search, read and edit files within their clearance. Save changes before leaving the editor.

In **Messages**, select an agent ID for a private message or `*` to message everyone. To create a group, choose **+ Group**, select the new group and click **Add member**. Use **Refresh** to see newly added groups.

## Test and shut down

Run `python -m unittest -v` to run the automated tests. Press Ctrl+C in the server terminal to stop it. Back up the entire `data` folder, including `master.key`, which is required to decrypt existing files.

Use fictional data and the default loopback address. Network traffic is unencrypted. See [README.md](README.md) for technical details.
