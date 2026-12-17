async def _coordinator(uid, account_id, team, writer, key, iv, region):
    deadline = time.time() + 10.0
    while time.time() < deadline:
        async with team["lock"]:
            if len(team["peers"]) >= 4:
                break
        await asyncio.sleep(0.05)
    async with team["lock"]:
        is_leader = team["leader"] == uid
        peers = dict(team["peers"])
    if not is_leader:
        return
    state.log(f"[SQUAD] {uid} leading — creating room", "success")
    await asyncio.sleep(0.1)
    writer.write(pkt_create_team(key, iv, region))
    await writer.drain()
    await asyncio.sleep(0.2)
    for tu, p in peers.items():
        if tu == uid or not str(p.get("account_id")).isdigit():
            continue
        try:
            writer.write(pkt_invite(int(p["account_id"]), key, iv, region))
            await writer.drain()
        except Exception:
            pass
        await asyncio.sleep(0.02)
    last = 0.0
    while not state.is_paused(uid):
        if time.time() - last >= 12.0:
            try:
                writer.write(pkt_ready(int(account_id), key, iv, region))
                await writer.drain()
                await asyncio.sleep(0.15)
                writer.write(pkt_start_match(int(account_id), key, iv, region))
                await writer.drain()
                last = time.time()
                state.log(f"[SQUAD] match search started by {uid}", "info")
            except Exception:
                pass
        await asyncio.sleep(0.5)


async def run_worker(acc: dict, auth_uid: str, region: str, group_id: str):
    uid, account_id = str(acc["uid"]), str(acc.get("account_id") or acc["uid"])
    region = str(region or acc.get("region") or "BD").upper()
    key = acc.get("aes_ak") or AES_KEY
    iv = acc.get("iv_i") or AES_IV
    team = _team_states.setdefault(group_id, {
        "lock": asyncio.Lock(), "peers": {}, "leader": None})

    writer = None
    tasks = []
    try:
        addrs = str(acc.get("functional_addrs") or "202.81.106.94:39699")
        host, _, port = addrs.partition(":")
        rip = await resolve(host)
        reader, writer = await asyncio.wait_for(
            asyncio.open_connection(rip, int(port or 39699), family=socket.AF_INET), 8.0)
        try:
            s = writer.get_extra_info("socket")
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
        except Exception:
            pass

        writer.write(bytes.fromhex(await tcp_startup(
            account_id, acc.get("token") or "", acc.get("server_time") or int(time.time()),
            key, iv, region)))
        await writer.drain()
        writer.write(keepalive(region))
        await writer.drain()
        state.update_status(uid, "ONLINE")
        state.log(f"[GATEWAY] {uid} connected {rip}:{port}", "success")

        async def ka():
            while not state.is_paused(uid):
                await asyncio.sleep(3.0)
                try:
                    writer.write(keepalive(region))
                    await writer.drain()
                except Exception:
                    return

        tasks.append(asyncio.create_task(ka()))
        async with team["lock"]:
            team["peers"][uid] = {"writer": writer, "account_id": account_id}
            if team["leader"] is None or uid < str(team["leader"]):
                team["leader"] = uid
        tasks.append(asyncio.create_task(
            _coordinator(uid, account_id, team, writer, key, iv, region)))

        buf = bytearray()

        async def frame():
            while True:
                if len(buf) >= 5 and buf[1] == 0:
                    ln = int.from_bytes(buf[2:5], "big")
                    if 0 < ln <= 65536:
                        while len(buf) < 5 + ln:
                            more = await reader.read(8192)
                            if not more:
                                return b""
                            buf.extend(more)
                        out = bytes(buf[:5 + ln])
                        del buf[:5 + ln]
                        return out
                chunk = await asyncio.wait_for(reader.read(8192), 1.0)
                if not chunk:
                    return b""
                buf.extend(chunk)

        while not state.is_paused(uid):
            try:
                data = await frame()
            except asyncio.TimeoutError:
                continue
            if not data:
                break
            hx = data.hex()

            if hx.startswith("05") and len(data) > 10:
                if team["leader"] and team["leader"] != uid:
                    try:
                        writer.write(pkt_accept(int(team["leader"]), group_id, key, iv, region))
                        await writer.drain()
                        writer.write(pkt_ready(int(account_id), key, iv, region))
                        await writer.drain()
                        state.log(f"[SQUAD] {uid} joined room", "success")
                    except Exception:
                        pass
                continue

            if hx.startswith("0300") and len(data) >= 150:
                try:
                    dec = decode_proto(data[5:])
                    r5 = dec.get("5", {}).get("data", {})
                    server = r5.get("2", {}).get("data")
                    udp_key = r5.get("3", {}).get("data")
                    tok = r5.get("4", {}).get("data")
                    code = (dec.get("42", {}).get("data")
                            or r5.get("42", {}).get("data") or "30142")
                    blk = r5.get("1", {}).get("data") or 0
                    if not (server and udp_key and tok):
                        continue
                    proc, load, hello = await build_startup(
                        tok, udp_key, code, account_id, blk, server, region,
                        acc.get("access_token") or "")
                    idx = state.next_match(uid)
                    state.update_status(uid, "IN_MATCH")
                    task = asyncio.create_task(play_game(
                        server, proc, load, hello, udp_key, account_id,
                        region, key, iv, idx))
                    _match_tasks.setdefault(uid, []).append(task)
                except Exception as e:
                    state.log(f"[MATCH] parse error: {e}", "error")
    except Exception as e:
        state.log(f"[WORKER] {uid}: {e}", "error")
    finally:
        for t in tasks:
            t.cancel()
        if writer and not writer.is_closing():
            writer.close()
        state.update_status(uid, "OFFLINE")
        async with team["lock"]:
            team["peers"].pop(uid, None)


async def account_loop(uid, password, region=None, group_id="default"):
    uid = str(uid)
    while True:
        try:
            state.update_status(uid, "CONNECTING")
            acc = await process_account(uid, password, region or "BD")
            if acc == "BANNED":
                state.update_status(uid, "BANNED")
                state.log(f"[BANNED] {uid}", "error")
                return
            if not acc:
                await asyncio.sleep(2)
                continue
            state.register_account(acc, group_id=group_id)
            state.log(f"[AUTH] {uid} ({acc.get('nickname')})", "success")
            await run_worker(acc, uid, region or acc["region"], group_id)
            await asyncio.sleep(0.2)
        except asyncio.CancelledError:
            state.update_status(uid, "OFFLINE")
            return
        except Exception as e:
            state.log(f"[LOOP] {uid}: {e}", "error")
            await asyncio.sleep(1.5)


def sync_pause(targets, paused: bool):
    for t in list(targets):
        for task in _match_tasks.get(str(t), []):
            if paused and not task.done():
                task.cancel()


def cancel_matches(uid):
    for task in _match_tasks.pop(str(uid), []):
        if not task.done():
            task.cancel()


def reset_team(gid: str):
    _team_states.pop(gid, None)
    _team_states[gid] = {"lock": asyncio.Lock(), "peers": {}, "leader": None}


async def join_clan(token, clan_id, region="BD", server_url=None):
    try:
        raw = encode_varint(0x08) + encode_varint(int(clan_id))
        payload = AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(pad(raw, AES.block_size))
        base = config.normalize_url(server_url, region)
        hdrs = {
            "Authorization": f"Bearer {token}", "Content-Type": "application/octet-stream",
            "ReleaseVersion": config.RELEASE_VERSION, "X-GA": "v1 1",
            "X-Unity-Version": "2018.4.12f1",
            "Host": base.replace("https://", "").split("/")[0],
        }
        async with http().post(f"{base}/RequestJoinClan", headers=hdrs, data=payload) as r:
            if r.status == 200:
                state.log(f"[GUILD] join request sent {clan_id}", "success")
                return True
    except Exception:
        pass
    return False


def _members(raw: bytes) -> Dict[str, int]:
    out = {}
    for off in (0, 64, 48, 32, 16):
        if len(raw) <= off + 6:
            continue
        try:
            pb = infoClan_pb2.GuildInfoResponse()
            pb.ParseFromString(raw[off:])
            for m in pb.members:
                mu = str(m.basicInfo.uid or 0)
                if mu and mu != "0":
                    out[mu] = int(m.weeklyActivity or m.contribution or 0)
            if out:
                return out
        except Exception:
            pass
    return out


async def fetch_clan(clan_id: str, region="BD", force=False) -> dict:
    cid = str(clan_id).strip()
    if not cid.isdigit():
        return {"ok": False, "clan_id": cid}
    hit = _guild_cache.get(cid)
    if hit and not force and time.time() - hit[0] < _guild_ttl:
        return hit[1]

    token, base = state.pick_token(region)
    out = {"ok": False, "clan_id": cid, "clan_name": f"Guild {cid}",
           "level": 1, "member_count": 0, "capacity": 55, "slogan": "",
           "total_glory": 0, "weekly_glory": 0, "members": {}}
    if not token:
        return out
    try:
        req = infoClan_pb2.GuildReq()
        req.guildId = int(cid)
        req.garena = 1
        payload = AES.new(AES_KEY, AES.MODE_CBC, AES_IV).encrypt(
            pad(req.SerializeToString(), AES.block_size))
        hdrs = {
            "Authorization": f"Bearer {token}", "X-GA": "v1 1",
            "X-GA-SV": str(int(time.time())), "ReleaseVersion": config.RELEASE_VERSION,
            "X-Unity-Version": "2018.4.12f1",
            "Content-Type": "application/x-www-form-urlencoded",
            "Host": base.replace("https://", "").split("/")[0],
        }
        async with http().post(f"{base}/GetClanMainPageInfo", headers=hdrs, data=payload) as r:
            if r.status == 200:
                raw = await r.read()
                for off in (0, 64, 48, 32, 16):
                    try:
                        pb = infoClan_pb2.GuildInfoResponse()
                        pb.ParseFromString(raw[off:])
                        if pb.guildInfo.clanName or pb.guildInfo.clanId:
                            gi = pb.guildInfo
                            out.update({
                                "ok": True, "clan_name": gi.clanName or out["clan_name"],
                                "level": int(gi.clanLevel or 1),
                                "capacity": int(gi.capacity or 55),
                                "member_count": int(gi.memberNum or 0),
                                "slogan": gi.slogan or "",
                                "total_glory": int(gi.totalActivity or 0),
                                "weekly_glory": int(gi.weeklyActivity or 0),
                                "members": _members(raw),
                            })
                            break
                    except Exception:
                        pass
        if out["ok"]:
            async with http().post(f"{base}/GetClanMembers", headers=hdrs, data=payload) as r:
                if r.status == 200:
                    out["members"].update(_members(await r.read()))
    except Exception:
        pass
    _guild_cache[cid] = (time.time(), out)
    return out