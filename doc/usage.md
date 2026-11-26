#### After pip install -e .
appimage-launch /path/to/MyApp.AppImage

#### Or without installing:
make launch-test APPIMAGE=/path/to/MyApp.AppImage

#### Or directly:
HOME=test/home python -m app_dir_launcher.appimage_launch test/appimages-to-test/Google-Chrome-stable-156.0.8078.47-1-x86_64.appimage
