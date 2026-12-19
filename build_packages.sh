#!/usr/bin/env bash
set -euo pipefail
umask 022
cd "$(dirname "$0")"
VERSION="1.4.0"
APP_NAME="sparkassistant"
MAINTAINER="Zhaozikai110812 <zhaozikai110812@users.noreply.github.com>"
DESCRIPTION="火花助手 GTK 桌面客户端"
OUT="${OUTPUT_DIR:-$PWD}"
mkdir -p "$OUT"
OUT="$(realpath "$OUT")"
stage="$(mktemp -d)"
trap 'rm -rf -- "$stage"' EXIT
deb="$stage/deb"
app="$deb/usr/share/$APP_NAME"
mkdir -p "$app/web_ui" "$deb/usr/bin" "$deb/usr/share/applications" "$deb/DEBIAN"
# Build with the lockfile in a private directory, never erase tracked package trees.
mkdir "$stage/web_ui"
cp -R web_ui/{public,src,package.json,package-lock.json,index.html,tsconfig*.json,vite.config.ts} "$stage/web_ui/"
(cd "$stage/web_ui" && npm ci --no-audit --no-fund && npm run build)
cp -R "$stage/web_ui/dist" "$app/web_ui/"
install -m 644 {add_client_gui,client_filter,client_settings,gui_gtk,open_browser,progress_ui,runner,scheduler,tray_runner,web_server}.py requirements.txt donate.png "$app/"
install -m 644 sparkassistant.desktop "$deb/usr/share/applications/"
install -Dm 644 spark-native/ICON_256.PNG "$deb/usr/share/icons/hicolor/256x256/apps/sparkassistant.png"
install -m 755 sparkassistant-launcher.sh "$deb/usr/bin/sparkassistant"
chmod -R a+rX "$deb/usr"

cat > "$deb/DEBIAN/control" <<EOF
Package: $APP_NAME
Version: $VERSION
Architecture: amd64
Maintainer: $MAINTAINER
Depends: python3 (>= 3.10), python3-venv, python3-gi, python3-gi-cairo, gir1.2-gtk-4.0, gir1.2-adw-1 (>= 1.2), gir1.2-gtk-3.0, gir1.2-ayatanaappindicator3-0.1 | gir1.2-appindicator3-0.1, util-linux, diffutils
Recommends: cron, zenity
Description: $DESCRIPTION
 Desktop client with independent customer and contact controls.
EOF
dpkg-deb --root-owner-group --build "$deb" "$OUT/${APP_NAME}_${VERSION}_amd64.deb"

if command -v rpmbuild >/dev/null; then
    rpm_dir="$stage/rpm"
    mkdir -p "$rpm_dir"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}
    tar -czf "$rpm_dir/SOURCES/$APP_NAME-$VERSION.tar.gz" -C "$deb" usr
    cat > "$rpm_dir/SPECS/$APP_NAME.spec" <<EOF
%global debug_package %{nil}
Name: $APP_NAME
Version: $VERSION
Release: 1%{?dist}
Summary: $DESCRIPTION
License: MIT
Source0: %{name}-%{version}.tar.gz
Requires: python3 >= 3.10, python3-pip, python3-gobject, gtk4, gtk3, libadwaita >= 1.2, util-linux, diffutils
Recommends: libappindicator-gtk3, cronie, zenity
BuildArch: noarch

%description
$DESCRIPTION

%prep
%setup -c

%install
mkdir -p %{buildroot}
cp -r usr %{buildroot}/

%files
/usr/share/sparkassistant
/usr/share/applications/sparkassistant.desktop
/usr/share/icons/hicolor/256x256/apps/sparkassistant.png
/usr/bin/sparkassistant
EOF
    rpmbuild --define "_topdir $rpm_dir" -bb "$rpm_dir/SPECS/$APP_NAME.spec"
    cp "$rpm_dir"/RPMS/noarch/*.rpm "$OUT/"
else
    echo "未安装 rpmbuild，跳过 RPM。"
fi

if [[ ${1:-} != --desktop-only && -d build_fnnas && -x /tmp/fnpack ]]; then
    cp -R build_fnnas "$stage/"
    cp -r *.py requirements.txt donate.png "$stage/build_fnnas/app/"
    mkdir -p "$stage/build_fnnas/app/web_ui"
    cp -R "$app/web_ui/dist/." "$stage/build_fnnas/app/web_ui/dist/"
    (cd "$stage" && /tmp/fnpack build --directory build_fnnas)
    mv "$stage/sparkassistant.fpk" "$OUT/${APP_NAME}_${VERSION}_amd64.fpk"
fi
