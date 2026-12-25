-- A copy of the run on screen, kept in step by automation/tasks/gambit.py. The screen decides which cards are drawn, the
-- money and the score; the rules decide what a play is worth. Every function here is replayed from the journal on a resume.
local cls = _SP.MakeClass
local Random, Controller = cls("lc_B_LCGRandom"), cls("lc_B_GameController")
local E = _SP.DataManager.DataEnumTypeConfig
local STONE = E.EBalatroPorkerBuff.StoneCard
Live = {}
local ctl, gm, kept, last, expected

local function list(t) local o = {}; for i = 1, #t do o[i] = t[i] end return o end  -- Python lists arrive as tables

function Live.new(level)
  local row = _SP.DataManager:GetTableRowByID("P_BalatroPVELevelTable", level)
  ctl = Controller.New(Random.New(level), CFG, row.CharacterID, level, 1, false)
  gm = ctl.GameManager
  gm.TrackDataReport_Balatro_ResourceChangeCard = function() end
  if row.CharacterID == 1 then gm.CurrentMoney = gm.CurrentMoney + 10 end
  local rounds, hell = 0, row.HellStartRoundIndex or 0
  for r in pairs(gm.PVEFieldCache[row.FieldID]) do rounds = math.max(rounds, r) end
  last = hell > 0 and hell - 1 or rounds
  gm:InitializeDeck()
  gm:RecalcMaxJokerSlots()
  kept = {}
end

function Live.startRound() ctl:LeaveShop(); kept = {} end

local function keep(gone)
  kept = {}
  for i, c in ipairs(gm.HandCards) do if not gone[i] then kept[#kept + 1] = c end end
end

-- cards: {{rank, suit}, ...} as they lie on screen; rank 0 is a card without one. Returns what did not fit.
function Live.sync(cards, money, total, plays, discards)
  -- A play or discard outside our journal invalidates the retained hand.
  if plays < gm.HandsRemaining or discards < gm.DiscardsRemaining then kept = {} end
  local isKept, odd = {}, {}
  for _, c in ipairs(kept) do isKept[c] = true end
  for _, c in ipairs(gm.HandCards) do if not isKept[c] then table.insert(gm.DeckCards, c) end end
  local function take(pool, n, s, anySuit)
    for i, c in ipairs(pool) do
      local stone = c.BuffType == STONE
      if (n == 0 and stone) or (not stone and c.Number == n and (c.Suit == s or anySuit)) then return table.remove(pool, i) end
    end
  end
  local hand, pool = {}, list(kept)
  for i, k in ipairs(cards) do
    local n, s = k[1], k[2]
    local c = take(pool, n, s) or take(gm.DeckCards, n, s)
    -- Glass breakage is random. A visible card overrides a simulated break.
    if not c then
      for j, broken in ipairs(gm.DestructCards) do
        if broken.IsBroken and broken.Number == n and broken.Suit == s then
          c = table.remove(gm.DestructCards, j)
          c.IsBroken = false
          break
        end
      end
    end
    if not c then
      odd[#odd + 1] = n .. "/" .. s
      c = take(pool, n, s, true) or take(gm.DeckCards, n, s, true) or gm:_CreatePoker(math.max(n, 2), math.max(s, 1), n == 0 and STONE or nil)
      if n > 0 and s > 0 then c.Suit = s end
    end
    hand[i] = c
  end
  for _, c in ipairs(pool) do odd[#odd + 1] = "lost " .. tostring(c.Number) .. "/" .. tostring(c.Suit); table.insert(gm.DeckCards, c) end
  gm.HandCards, kept = hand, list(hand)
  gm.CurrentMoney, ctl.TotalScore, gm.HandsRemaining, gm.DiscardsRemaining = money, total, plays, discards
  return table.concat(odd, " ")
end

function Live.act() return Policy.act(gm, ctl.TotalScore) end
function Live.tarot() return Policy.tarot(gm) end

function Live.play(cards)
  cards = list(cards)
  local gone = {}
  for _, i in ipairs(cards) do gone[i] = true end
  keep(gone)
  local res = ctl:PlayHand(cards)
  local alive = {}
  for _, c in ipairs(gm.HandCards) do alive[c] = true end
  for i = #kept, 1, -1 do if not alive[kept[i]] then table.remove(kept, i) end end
  return res.score
end

function Live.discard(cards)
  cards = list(cards)
  local gone = {}
  for _, i in ipairs(cards) do gone[i] = true end
  keep(gone)
  return ctl:DiscardCards(cards)
end

function Live.useTarot(index, cards)
  local ok = ctl:UseConsumable(index, list(cards))
  kept = list(gm.HandCards)
  return ok
end

function Live.endRound(money)
  gm:EndRound(gm.TargetScore)
  gm:CalcBlindReward(true)
  gm.CurrentMoney, kept = money, {}
end

-- items: {{type, id, edition, price}, ...} in the order shown (type 1 Informant, 2 Lager, 3 Wax Seal here).
local TYPES = {E.EBalatroShopItemType.Joker, E.EBalatroShopItemType.Planet, E.EBalatroShopItemType.Tarot}
local TABLES_OF = {"P_BalatroJokersTable", "P_BalatroPlanetsTable", "P_BalatroTarotsTable"}
local function item(k)
  local row = _SP.DataManager:GetTableRowByID(TABLES_OF[k[1]], k[2])
  local d = {ID = row.ID, Price = k[4], Quality = row.Quality}
  if k[1] == 1 then d.JokerID, d.JokerType, d.Edition = row.ID, row.Type, k[3]
  elseif k[1] == 2 then d.PlanetType, d.TargetHandType = row.Type, row.TargetHandType
  else d.TarotType = row.Type end
  return {Type = TYPES[k[1]], Data = d}
end
function Live.shop(items, money, rerollCost, rerolls)
  gm.CurrentMoney = money
  local t = {}
  for i = 1, #items do t[i] = item(items[i]) end
  return Policy.shop(gm, t, rerollCost, rerolls, last)
end

function Live.buy(k, fate)
  if k[1] == 1 then
    gm:AddJoker(k[2], k[3])
    if fate then gm.JokerSlots[#gm.JokerSlots].IsEternal = true end
  else
    table.insert(k[1] == 2 and gm.PendingPlanets or gm.ConsumableSlots, ctl:_RestoreConsumable(TYPES[k[1]], k[2]))
    ctl:UsePendingPlanets()
  end
  gm:RecalcHandLimit()
end
function Live.sell(index) gm:SellJoker(index); gm:RecalcHandLimit() end
function Live.sellTarot(index) gm:SellConsumable(index) end
function Live.reroll() gm.ShopRefreshCount = (gm.ShopRefreshCount or 0) + 1 end
function Live.useInShop(index) return ctl:UseConsumable(index, {1}) end

-- Informants in the order that scores best: the joker IDs, left to right.
function Live.order()
  local before = list(gm.JokerSlots)
  Policy.sortJokers(gm)
  local ids, same = {}, true
  for i, j in ipairs(gm.JokerSlots) do ids[i] = j.JokerID; same = same and before[i] == j end
  gm.JokerSlots = before
  return ids, same
end
function Live.setOrder(ids)
  local pool, out = list(gm.JokerSlots), {}
  for i = 1, #ids do for k, j in ipairs(pool) do if j.JokerID == ids[i] then out[i] = table.remove(pool, k); break end end end
  for _, j in ipairs(pool) do out[#out + 1] = j end
  gm.JokerSlots = out
end

-- What the screen says is in the slots: {{id, edition, fate}, ...} and Wax Seal ids. Known Informants keep their growth.
function Live.setInventory(jokers, tarots)
  if jokers then
    local pool, out = list(gm.JokerSlots), {}
    for i = 1, #jokers do
      local k, found = jokers[i], nil
      for n, j in ipairs(pool) do if j.JokerID == k[1] then found = table.remove(pool, n); break end end
      if not found then
        gm.JokerSlots, gm.MaxJokerSlots = {}, 99
        gm:AddJoker(k[1], k[2])
        found = gm.JokerSlots[1]
        found.IsEternal = k[3]
      end
      out[i] = found
    end
    gm.JokerSlots = out
    gm:RecalcMaxJokerSlots()
    gm:RecalcHandLimit()
  end
  if tarots then
    gm.ConsumableSlots = {}
    for i = 1, #tarots do gm.ConsumableSlots[i] = ctl:_RestoreConsumable(TYPES[3], tarots[i]) end
  end
end

function Live.info()
  local ids, tarots = {}, {}
  for i, j in ipairs(gm.JokerSlots) do ids[i] = j.JokerID end
  for i, c in ipairs(gm.ConsumableSlots) do tarots[i] = c.Data.ID end
  return {round = gm.CurrentRound, last = last, target = gm.TargetScore, total = ctl.TotalScore, money = gm.CurrentMoney, jokers = ids, tarots = tarots,
    maxJokers = gm.MaxJokerSlots, hand = #gm.HandCards, limit = gm.HandLimit, deck = #gm.DeckCards, all = gm:GetAllDeckCardsCount(),
    plays = gm.HandsRemaining, discards = gm.DiscardsRemaining}
end
