-- Scarlet Gambit player. Reads only what a player can see (hand, jokers, shop, which cards are left in the deck,
-- never their order) and scores plays with the game's own calculator.
local E = _SP.DataManager.DataEnumTypeConfig
local J, BUFF, ITEM, TAROT = E.EBalatroJokerType, E.EBalatroPorkerBuff, E.EBalatroShopItemType, E.EBalatroTarotType
Policy = {}
Params = {
  discard_samples = 12, shop_samples = 16, shop_extra_cards = 3,
  discard_edge = 1.05,  -- discard when the expected play is this much better
  buy_min = 0.05,       -- log-score gain a purchase needs, plus price_weight per coin
  price_weight = 0.012, sell_margin = 0.12,
  save_from_round = 3, save_floor = 10, reroll_keep = 14, max_rerolls = 3,
  reorder = 1,          -- 0: leave informants in the order they were bought (no dragging)
}

-- Informants worth more than their first hand shows: they grow, or pay. Log-score units at the start of a run.
local GROWTH = {
  [J.TheRunner] = .15, [J.UseItem] = .35, [J.DiscordGrow] = .2, [J.HandGrow] = .3, [J.OneTurnKill] = .15, [J.Magic] = .25,
  [J.SuitStraight] = .1, [J.SparePair] = .3, [J.GoldenJoker] = .15, [J.SpaceJoker] = .35, [J.HandLevelUp] = .25,
  [J.Hologram] = .05, [J.SpareCards] = .15, [J.Drunkard] = .1, [J.HappyAndy] = .1, [J.RefreshStronger2] = .1, [J.Satellite] = .1,
  [J.MarbleJoker] = -.1,
}
-- These multiply, so they belong to the right of everything that adds.
local MULTIPLIES = {}
for _, n in ipairs({"Tribe", "Order", "Acrobat", "SteelJoker", "Vampire", "UseItem", "DiscordGrow", "Hologram", "OneTurnKill",
  "Yorick", "RefreshStronger2", "FaceDestruction", "LuckyTrigger", "MarkVariety", "Triboulet", "Constellation"}) do
  MULTIPLIES[J[n]] = true
end

-- Dice used while thinking: always the middle roll, so nothing leaks from the run's real seed.
local thinking = {random = function() return .5 end, randomInt = function(_, a, b)
  if not b then a, b = 1, a end
  return math.floor(.5 * (b - a + 1)) + a
end}

local function save(gm)
  local s = {gm = {}, jokers = {}, levels = {}, rng = {}, realrng = gm.LCGRandom}
  gm.LCGRandom = thinking
  for k, v in pairs(gm) do s.gm[k] = v end
  for t, l in pairs(gm.HandLevels) do s.levels[t] = l end
  for i, j in ipairs(gm.JokerSlots) do
    s.rng[i], j.LCGRandom = j.LCGRandom, thinking
    local c = {}
    for k, v in pairs(j) do c[k] = v end
    s.jokers[i] = c
  end
  return s
end
local function restore(gm, s)
  for k, v in pairs(s.gm) do if gm[k] ~= v then gm[k] = v end end
  for t, l in pairs(s.levels) do gm.HandLevels[t] = l end
  for i, j in ipairs(gm.JokerSlots) do
    local c = s.jokers[i]
    for k in pairs(j) do if c[k] == nil then j[k] = nil end end
    for k, v in pairs(c) do if j[k] ~= v then j[k] = v end end
  end
end
local function finish(gm, s)
  restore(gm, s)
  gm.LCGRandom = s.realrng
  for i, j in ipairs(gm.JokerSlots) do j.LCGRandom = s.rng[i] end
end

local function isStone(c) return c.BuffType == BUFF.StoneCard end
local function rank(c) return isStone(c) and 0 or (c.Number == 1 and 14 or c.Number) end
-- Cards score in the order they lie in the hand, which the game keeps sorted like this; some Informants look at the first one.
local function handOrder(a, b)
  local x, y = a.Number == 1 and 14 or a.Number or 0, b.Number == 1 and 14 or b.Number or 0
  if x ~= y then return x > y end
  if (a.Suit or 0) ~= (b.Suit or 0) then return (a.Suit or 0) < (b.Suit or 0) end
  if (a.BuffType or 0) ~= (b.BuffType or 0) then return (a.BuffType or 0) > (b.BuffType or 0) end
  return (a.Edition or 0) > (b.Edition or 0)
end

local function score(gm, s, cards, hand)
  cards = {table.unpack(cards)}
  table.sort(cards, handOrder)
  local buffs = {}
  for i, c in ipairs(cards) do buffs[i] = {c.BuffType, c.BuffValue, c.IsBroken} end
  local realHand = gm.HandCards
  gm.HandCards = hand
  local v, d = gm:CalculateScore(cards)
  gm.HandCards = realHand
  for i, c in ipairs(cards) do c.BuffType, c.BuffValue, c.IsBroken = buffs[i][1], buffs[i][2], buffs[i][3] end
  restore(gm, s)
  return math.floor(v), d and d.handType
end

local BUFF_WORTH = {[BUFF.MultCard] = 14, [BUFF.BonusCard] = 9, [BUFF.WildCard] = 4, [BUFF.GlassCard] = 25, [BUFF.LuckyCard] = 12,
  [BUFF.StoneCard] = 6, [BUFF.SteelCard] = -20, [BUFF.GoldCard] = -10}
local EDITION_WORTH = {[2] = 10, [3] = 16, [4] = 25}
-- How much we like to have this card in a play.
local function worth(c) return rank(c) + (BUFF_WORTH[c.BuffType or 0] or 0) + (EDITION_WORTH[c.Edition or 0] or 0) end
local function has(gm, type) for _, j in ipairs(gm.JokerSlots) do if j.JokerType == type then return true end end return false end

-- Rules the owned informants bend.
local function rules(gm)
  return {len = has(gm, J.FourFinger) and 4 or 5, gap = has(gm, J.Shortcut) and 2 or 1, merge = has(gm, J.BlurredJoker)}
end
local MERGED = {1, 2, 2, 1}
local function inSuit(c, suit, r)
  return c.BuffType == BUFF.WildCard or (r.merge and MERGED[c.Suit] == suit) or (not r.merge and c.Suit == suit)
end

local function group(cards, r)
  local byRank, bySuit = {}, {}
  for _, c in ipairs(cards) do
    if not isStone(c) then
      local n = rank(c)
      byRank[n] = byRank[n] or {}
      table.insert(byRank[n], c)
      for s = 1, 4 do if inSuit(c, s, r) then bySuit[s] = bySuit[s] or {}; table.insert(bySuit[s], c) end end
    end
  end
  return byRank, bySuit
end

-- The plays worth scoring: best card choice for every hand type, plain and padded to five cards.
local function candidates(hand, r)
  local out, seen, sorted, index = {}, {}, {}, {}
  for i, c in ipairs(hand) do sorted[i] = c; index[c] = i end
  table.sort(sorted, function(a, b)
    local x, y = worth(a), worth(b)
    if x ~= y then return x > y end
    return index[a] < index[b]
  end)
  local function add(cards)
    if #cards == 0 or #cards > 5 then return end
    local key = 0
    for _, c in ipairs(cards) do key = key | (1 << index[c]) end
    if not seen[key] then seen[key] = true; out[#out + 1] = cards end
  end
  local function addPadded(cards)
    add(cards)
    if #cards >= 5 then return end
    local used, high, low = {}, {}, {}
    for i, c in ipairs(cards) do used[c] = true; high[i], low[i] = c, c end
    for i = 1, #sorted do if #high < 5 and not used[sorted[i]] then high[#high + 1] = sorted[i] end end
    for i = #sorted, 1, -1 do
      local c = sorted[i]
      if #low < 5 and not used[c] and c.BuffType ~= BUFF.SteelCard and c.BuffType ~= BUFF.GoldCard then low[#low + 1] = c end
    end
    add(low); add(high)
  end
  local function take(g, n) local t = {}; for i = 1, n do t[i] = g[i] end return t end
  local function join(a, b)
    local t = {table.unpack(a)}
    for _, c in ipairs(b) do t[#t + 1] = c end
    return t
  end

  local byRank, bySuit = group(sorted, r)
  local groups = {}
  for n = 14, 2, -1 do if byRank[n] then groups[#groups + 1] = byRank[n] end end
  for _, g in ipairs(groups) do
    for n = 2, math.min(4, #g) do addPadded(take(g, n)) end
    for _, h in ipairs(groups) do
      if h ~= g and #g >= 2 and #h >= 2 then
        if #g >= 3 then add(join(take(g, 3), take(h, 2))) end
        if rank(g[1]) > rank(h[1]) then addPadded(join(take(g, 2), take(h, 2))) end
      end
    end
  end
  addPadded({sorted[1]})
  if groups[1] then addPadded({groups[1][1]}) end
  for s = 1, 4 do
    local g = bySuit[s]
    if g and #g >= r.len then
      addPadded(take(g, math.min(5, #g)))
      if r.len == 4 then addPadded(take(g, 4)) end
    end
  end

  -- Straights: walk the ranks upwards; also try each suit's own cards so straight flushes show up.
  byRank[1] = byRank[14]
  local found = 0
  local function walk(chain, n)
    if found > 14 then return end
    if #chain >= r.len then
      found = found + 1
      for s = 0, 4 do
        if s == 0 or (bySuit[s] and #bySuit[s] >= r.len) then
          local cards = {}
          for i, m in ipairs(chain) do
            cards[i] = byRank[m][1]
            for _, c in ipairs(s > 0 and byRank[m] or {}) do if inSuit(c, s, r) then cards[i] = c; break end end
          end
          addPadded(cards)
        end
      end
      if #chain == 5 then return end
    end
    for m = n + 1, math.min(14, n + r.gap) do
      if byRank[m] and not (m == 14 and chain[1] == 1) then
        chain[#chain + 1] = m
        walk(chain, m)
        chain[#chain] = nil
      end
    end
  end
  for n = 14, 1, -1 do if byRank[n] then walk({n}, n) end end
  return out
end

local function everyPlay(hand)
  local plays, pick = {}, {}
  local function go(i)
    if #pick > 0 then plays[#plays + 1] = {table.unpack(pick)} end
    if #pick == 5 then return end
    for k = i, #hand do pick[#pick + 1] = hand[k]; go(k + 1); pick[#pick] = nil end
  end
  go(1)
  return plays
end

local function bestPlay(gm, s, hand, r, exhaustive)
  local best, bestCards, bestType = -1, nil, nil
  for _, cards in ipairs(exhaustive and everyPlay(hand) or candidates(hand, r)) do
    local v, t = score(gm, s, cards, hand)
    -- On a tie, throw in the extra cards: they are replaced by fresh ones.
    if v > best or (v == best and #cards > #bestCards) then best, bestCards, bestType = v, cards, t end
  end
  return best, bestCards, bestType
end

local function sample(pool, n)
  local copy, out = {table.unpack(pool)}, {}
  for i = 1, math.min(n, #copy) do
    local k = math.random(i, #copy)
    copy[i], copy[k] = copy[k], copy[i]
    out[i] = copy[i]
  end
  return out
end

-- Sets of cards worth keeping when discarding.
local function keeps(hand, r, bestCards)
  local out, seen = {}, {}
  local function add(cards)
    local set, key = {}, {}
    for _, c in ipairs(cards) do set[c] = true end
    for i, c in ipairs(hand) do
      if c.BuffType == BUFF.SteelCard then set[c] = true end
      key[i] = set[c] and "1" or "0"
    end
    key = table.concat(key)
    if not seen[key] then seen[key] = true; out[#out + 1] = set end
  end
  local byRank, bySuit = group(hand, r)
  local allPairs, top = {}, {}
  for n = 14, 2, -1 do
    if byRank[n] and #byRank[n] >= 2 then
      add(byRank[n])
      for _, c in ipairs(byRank[n]) do allPairs[#allPairs + 1] = c end
    end
  end
  add(allPairs)
  for s = 1, 4 do if bySuit[s] and #bySuit[s] >= 3 then add(bySuit[s]) end end
  for low = 1, 10 do
    local w = {}
    for n = low, low + 4 do local g = byRank[n == 1 and 14 or n]; if g then w[#w + 1] = g[1] end end
    if #w >= r.len - 1 then add(w) end
  end
  for _, c in ipairs(hand) do if rank(c) >= 11 then top[#top + 1] = c end end
  add(top)
  add(bestCards)
  return out
end

local function discardFor(hand, set)
  local rest = {}
  for _, c in ipairs(hand) do if not set[c] then rest[#rest + 1] = c end end
  table.sort(rest, function(a, b) return worth(a) < worth(b) end)
  while #rest > 5 do rest[#rest] = nil end
  return rest
end

local function indices(hand, cards)
  local set, out = {}, {}
  for _, c in ipairs(cards) do set[c] = true end
  for i, c in ipairs(hand) do if set[c] then out[#out + 1] = i end end
  return out
end

-- What to do with the hand: {kind = "play"|"discard", cards = {hand positions}, score, hand}
function Policy.act(gm, total)
  local hand, r, need = gm.HandCards, rules(gm), gm.TargetScore - total
  local s = save(gm)
  local best, cards, handType = bestPlay(gm, s, hand, r, #hand <= 9)
  local result = {kind = "play", cards = indices(hand, cards), score = best, hand = handType}
  if best < need and gm.DiscardsRemaining > 0 and #gm.DeckCards > 0 then
    local last = gm.HandsRemaining <= 1
    local function use(v) return (last and v >= need and need or 0) + math.min(v, need) end
    local top, topCards = use(best) * Params.discard_edge, nil
    -- Informants that count remaining discards must see one fewer.
    gm.DiscardsRemaining, s.gm.DiscardsRemaining = gm.DiscardsRemaining - 1, gm.DiscardsRemaining - 1
    for _, set in ipairs(keeps(hand, r, cards)) do
      local out = discardFor(hand, set)
      if #out > 0 then
        local gone, kept, sum = {}, {}, 0
        for _, c in ipairs(out) do gone[c] = true end
        for _, c in ipairs(hand) do if not gone[c] then kept[#kept + 1] = c end end
        for _ = 1, Params.discard_samples do
          local h = {table.unpack(kept)}
          for _, c in ipairs(sample(gm.DeckCards, gm.HandLimit - #kept)) do h[#h + 1] = c end
          sum = sum + use((bestPlay(gm, s, h, r)))
        end
        local v = sum / Params.discard_samples
        if v > top then top, topCards = v, out end
      end
    end
    s.gm.DiscardsRemaining = s.gm.DiscardsRemaining + 1
    if topCards then result = {kind = "discard", cards = indices(hand, topCards), score = top} end
  end
  finish(gm, s)
  return result
end

-- Average log score of a typical play, given everything owned. hands: shared card samples, so comparisons are fair.
local function strength(gm, hands)
  local s, r, sum = save(gm), rules(gm), 0
  local limit = gm.HandLimit + Params.shop_extra_cards
  for _, h in ipairs(hands) do
    local cut = {}
    for i = 1, math.min(limit, #h) do cut[i] = h[i] end
    sum = sum + math.log(math.max(1, (bestPlay(gm, s, cut, r))))
  end
  finish(gm, s)
  return sum / #hands
end
local function sampleHands(gm)
  local out = {}
  for i = 1, Params.shop_samples do out[i] = sample(gm.DeckCards, 16) end
  return out
end

function Policy.sortJokers(gm)
  if Params.reorder == 0 then return end
  local order = {}
  for i, j in ipairs(gm.JokerSlots) do
    order[i] = {j, (MULTIPLIES[j.JokerType] and 2 or 0) + (j.Edition == 4 and 1 or 0), i}
  end
  table.sort(order, function(a, b) if a[2] ~= b[2] then return a[2] < b[2] end return a[3] < b[3] end)
  for i, o in ipairs(order) do gm.JokerSlots[i] = o[1] end
end

local function growth(gm, type, lastRound)
  return (GROWTH[type] or 0) * math.max(0, math.min(1, (lastRound - gm.CurrentRound + 1) / 10))
end

-- Strength as if these were the informants owned, without their on-buy side effects.
local function strengthWith(gm, list, hands)
  local real, limit = gm.JokerSlots, gm.HandLimit
  gm.JokerSlots = list
  Policy.sortJokers(gm)
  gm:RecalcHandLimit()
  local v = strength(gm, hands)
  gm.JokerSlots, gm.HandLimit = real, limit
  return v
end

-- Tarot worth in log-score units; most are used on the next round's hand. 14-16 editions, 17 duplicate, 19 destroy.
local TAROT_WORTH = {[TAROT.TheEmpress] = .12, [TAROT.TheHierophant] = .12, [TAROT.TheJustice] = .14, [TAROT.TheMagic] = .06,
  [TAROT.TheChariot] = .12, [TAROT.TheLovers] = .03, [TAROT.TheTower] = .01, [TAROT.Devil] = .05,
  [TAROT.TheStar] = .05, [TAROT.TheMoon] = .05, [TAROT.TheSun] = .05, [TAROT.TheWorld] = .05,
  [14] = .1, [15] = .16, [16] = .22, [17] = .08, [19] = .08}
local SUIT_OF = {[TAROT.TheStar] = 3, [TAROT.TheMoon] = 4, [TAROT.TheSun] = 2, [TAROT.TheWorld] = 1}

-- One shop step: {kind = "buy", index, sell = joker position or nil} | "reroll" | {kind = "use", index} | "leave"
function Policy.shop(gm, items, rerollCost, rerolls, lastRound)
  local money = gm.CurrentMoney
  for i, c in ipairs(gm.ConsumableSlots) do
    if c.Data.TarotType == TAROT.TheHermit and (money >= 12 or lastRound - gm.CurrentRound < 2) then return {kind = "use", index = i} end
  end
  local hands = sampleHands(gm)
  local base = strength(gm, hands)
  local best, top = {kind = "leave"}, 0
  local floor = gm.CurrentRound >= Params.save_from_round and Params.save_floor or 0
  for i, item in ipairs(items) do
    local d = item.Data
    local function consider(gain, cost, sell)
      local after = money - cost
      if after < 0 then return end
      local bar = Params.buy_min + Params.price_weight * cost + (sell and Params.sell_margin or 0) + .02 * math.max(0, floor - after)
      if gain - bar > top then top = gain - bar; best = {kind = "buy", index = i, sell = sell, gain = gain} end
    end
    if item.Type == ITEM.Joker and d.Price <= money + 6 then
      local new = gm.JokerFactory:CreateJoker(d.JokerID, d.Edition)
      local g = growth(gm, new.JokerType, lastRound) - base
      if #gm.JokerSlots < gm.MaxJokerSlots then  -- the shop refuses a Negative one too while the slots are full
        local list = {table.unpack(gm.JokerSlots)}
        list[#list + 1] = new
        consider(strengthWith(gm, list, hands) + g, d.Price)
      else
        for k, old in ipairs(gm.JokerSlots) do
          if not old.IsEternal and old.Edition ~= 5 then  -- selling a Negative one frees no slot
            local list = {table.unpack(gm.JokerSlots)}
            list[k] = new
            consider(strengthWith(gm, list, hands) + g - growth(gm, old.JokerType, lastRound), d.Price - old:GetSalePrice(), k)
          end
        end
      end
    elseif item.Type == ITEM.Planet and d.Price <= money then
      local t = d.TargetHandType[1]
      gm.HandLevels[t] = gm.HandLevels[t] + 1
      local gain = strength(gm, hands) - base
      gm.HandLevels[t] = gm.HandLevels[t] - 1
      consider(gain + (has(gm, J.UseItem) and .5 * growth(gm, J.UseItem, lastRound) or 0), d.Price)
    elseif item.Type == ITEM.Tarot and d.Price <= money and #gm.ConsumableSlots < gm.MaxConsumableSlots then
      consider(d.TarotType == TAROT.TheHermit and (money >= 14 and .3 or 0) or TAROT_WORTH[d.TarotType] or 0, d.Price)
    end
  end
  if best.kind == "leave" and rerolls < Params.max_rerolls and money - rerollCost >= Params.reroll_keep then best = {kind = "reroll"} end
  return best
end

-- Which tarot to use on the current hand, if any: {index, cards}
function Policy.tarot(gm)
  if #gm.ConsumableSlots == 0 then return nil end
  local hand = gm.HandCards
  local s = save(gm)
  local _, play = bestPlay(gm, s, hand, rules(gm))
  finish(gm, s)
  local inPlay = {}
  for _, c in ipairs(play) do inPlay[c] = true end
  local function pick(n, wanted, order)
    local t = {}
    for _, c in ipairs(hand) do if wanted(c) then t[#t + 1] = c end end
    table.sort(t, function(a, b) return order(a) > order(b) end)
    while #t > n do t[#t] = nil end
    return #t > 0 and t or nil
  end
  local function plain(c) return (c.BuffType or 0) == 0 end
  local function idle(c) return plain(c) and not inPlay[c] and (c.Edition or 0) == 0 end
  local function low(c) return -worth(c) end
  local function played(c) return worth(c) + (inPlay[c] and 30 or 0) end
  for i, item in ipairs(gm.ConsumableSlots) do
    local t, n, cards = item.Data.TarotType, item.Data.Cfg.UseCount or 0, nil
    if t == TAROT.TheHermit then cards = gm.CurrentMoney >= 12 and {} or nil
    elseif t == TAROT.TheChariot or t == TAROT.Devil or t == TAROT.TheTower or t == 19 then cards = pick(n, idle, low)
    elseif t == 17 then cards = pick(n, function() return true end, worth)
    elseif t == 14 or t == 15 or t == 16 then
      cards = pick(n, function(c) return (c.Edition or 0) == 0 and c.BuffType ~= BUFF.SteelCard end, played)
    elseif SUIT_OF[t] then cards = pick(n, function(c) return plain(c) and c.Suit ~= SUIT_OF[t] end, rank)
    else cards = pick(n, plain, played) end
    if cards then return {index = i, cards = indices(hand, cards)} end
  end
end
