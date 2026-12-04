echo "Starting"
sleep 1
sleep 2
sleep 3
echo " Starting to install dependencies"
sleep 4
echo "hi"
sudo apt-get update
sudo apt-get install -y python3-pip
sudo apt update

set -euo pipefail

packages=(
	acl apt-file aria2 at attr autoconf automake bc bison build-essential
	bsdextrautils bzip2 ca-certificates ccache clang-format cmake command-not-found
	console-setup cpio cron curl dash debconf-utils debianutils diffutils dirmngr
	dnsutils dos2unix dpkg-dev ed file findutils flex gawk gcc gdb gettext-base git
	gnupg gpg grep groff-base gzip hostname htop iftop inetutils-ping iproute2
	iptables iputils-ping jq less libarchive-tools lsof lz4 make man-db mawk mc mtr-tiny nano ncdu
	net-tools netcat-openbsd nmap openssh-client openssl p7zip-full patch pciutils
	perl procps psmisc python3 python3-apt python3-pip python3-venv rsync screen sed
	software-properties-common sudo sysstat tar tcpdump tmux tree tzdata unzip
	usbutils util-linux vim-tiny wget whois xz-utils zip zstd fd-find ripgrep plocate
)

[[ "${#packages[@]}" -eq 100 ]] || { echo "Expected exactly 100 packages, found ${#packages[@]}" >&2; exit 1; }
download_dir="$(mktemp -d)"
trap 'sudo rm -rf "$download_dir"' EXIT

index=0
for package in "${packages[@]}"; do
	index=$((index + 1))
	echo "[$index/100] Downloading $package"
	(cd "$download_dir" && sudo apt-get download "$package")
	archive="$(find "$download_dir" -maxdepth 1 -type f -name '*.deb' -print -quit)"
	[[ -n "$archive" ]] || { echo "No package archive downloaded for $package" >&2; exit 1; }
	sudo rm -rf -- "$archive"
	echo "Removed downloaded archive for $package; waiting 2.5 seconds."
	sleep 0.05
done
