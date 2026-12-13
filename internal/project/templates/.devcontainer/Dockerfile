ARG IDF_VERSION={{.IDFVersion}}
FROM espressif/idf:${IDF_VERSION}

# Ensure ESP-IDF environment variables are loaded in interactive shells
RUN echo "source /opt/esp/idf/export.sh > /dev/null 2>&1" >> /root/.bashrc
