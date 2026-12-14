ARG IDF_VERSION={{.IDFVersion}}
FROM espressif/idf:${IDF_VERSION}

# Install lsusb (usbutils) for checking USB devices inside the container
RUN apt-get update \
    && apt-get install -y --no-install-recommends usbutils \
    && rm -rf /var/lib/apt/lists/*

# Ensure ESP-IDF environment variables are loaded in interactive shells
RUN echo "source /opt/esp/idf/export.sh > /dev/null 2>&1" >> /root/.bashrc

# "setchip" command and the current chip in the prompt
COPY esp.bashrc /etc/esp.bashrc
RUN echo "source /etc/esp.bashrc" >> /root/.bashrc
