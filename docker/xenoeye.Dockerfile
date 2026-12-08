FROM gcc:bookworm AS build
RUN apt-get update && apt-get install -y --no-install-recommends \
      git tclsh libboost-dev libboost-program-options-dev \
      libgtest-dev libpcap-dev postgresql-client \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN git clone https://github.com/vmxdev/xenoeye . \
    && git checkout d16866097384047ee9784361e19975c610cb6cc7 \
    && git submodule update --init
RUN autoreconf -i
RUN ./configure --sysconfdir=/etc/xenoeye --localstatedir=/var/lib --libexecdir=/var/lib/xenoeye/scripts
RUN make -j"$(nproc)"
RUN make install

FROM debian:bookworm-slim AS prod
RUN useradd -u 53842 -rlM -d /nonexistent -s /usr/sbin/nologin user
RUN apt-get update && apt-get install -y --no-install-recommends \
      libssl3 libatomic1 libpcap0.8 postgresql-client \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /usr/local/bin/xenoeye /usr/local/bin/xemkgeodb /usr/local/bin/xegeoq /usr/local/bin/xesflow /usr/local/bin/xemoclone /usr/local/bin/
COPY --from=build /var/lib/xenoeye /var/lib/xenoeye
COPY --from=build /etc/xenoeye /etc/xenoeye
COPY --from=build /app/LICENSE /usr/share/doc/xenoeye/LICENSE
RUN mkdir -p /var/lib/xenoeye/exp /var/lib/xenoeye/expfailed /var/lib/xenoeye/mo \
    && chown -R user:user /var/lib/xenoeye
VOLUME ["/var/lib/xenoeye"]
USER user:user
CMD ["/usr/local/bin/xenoeye"]
