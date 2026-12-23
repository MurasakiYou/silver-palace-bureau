-- A whole run, following the developers' own offline server (s_CSM_B_FakeNetwork).
local cls = _SP.MakeClass
local Random, Controller, Shop = cls("lc_B_LCGRandom"), cls("lc_B_GameController"), cls("lc_B_ShopManager")

function PlayRun(level, seed, stopAfter, trace)
  math.randomseed(seed)
  local row = _SP.DataManager:GetTableRowByID("P_BalatroPVELevelTable", level)
  local ctl = Controller.New(Random.New(seed), CFG, row.CharacterID, level, 1, false)
  local gm = ctl.GameManager
  gm.TrackDataReport_Balatro_ResourceChangeCard = function() end
  local shop = Shop.New(Random.New(seed * 7 + 1), CFG)
  if row.CharacterID == 1 then gm.CurrentMoney = gm.CurrentMoney + 10 end  -- deck 1's bonus comes from the server
  local rounds, hell = 0, row.HellStartRoundIndex or 0
  for r in pairs(gm.PVEFieldCache[row.FieldID]) do rounds = math.max(rounds, r) end
  local last = stopAfter or (hell > 0 and hell - 1 or rounds)
  gm:InitializeDeck()
  gm:RecalcMaxJokerSlots()
  local out = {level = level, seed = seed, last = last}
  local say = trace and function(...) print(string.format(...)) end or function() end
  while true do
    ctl:LeaveShop()
    say("-- round %d: target %d, money %d, jokers %d/%d", gm.CurrentRound, gm.TargetScore, gm.CurrentMoney, #gm.JokerSlots, gm.MaxJokerSlots)
    local won
    while won == nil do
      local t = Policy.tarot(gm)
      while t do
        local item = gm.ConsumableSlots[t.index]
        local ok = ctl:UseConsumable(t.index, t.cards)
        assert(ok, "tarot refused: " .. item.Data.TarotType)
        say("   tarot %d on %d cards", item.Data.TarotType, #t.cards)
        t = #gm.HandCards > 0 and Policy.tarot(gm) or nil
      end
      local a = Policy.act(gm, ctl.TotalScore)
      if a.kind == "discard" then
        assert(ctl:DiscardCards(a.cards), "discard refused")
        say("   discard %d (expect %.0f)", #a.cards, a.score)
      else
        local res = ctl:PlayHand(a.cards)
        say("   play %d cards, hand %d: expected %d, got %d (%d/%d)", #a.cards, a.hand or 0, a.score, res.score, ctl.TotalScore, gm.TargetScore)
        if res.resultType == "Win" then won = true elseif res.resultType == "Lose" then won = false end
      end
    end
    out.round = gm.CurrentRound
    if not won then out.win = false; break end
    local before = gm.CurrentMoney
    local ok, shopID = gm:EndRound(gm.TargetScore)
    local reward = gm:CalcBlindReward(true)
    gm.CurrentMoney = gm.MoneyAtBlindStart + gm.MoneyAtBlindPlaySell + reward.goldDelta
    if not ok or gm.CurrentRound > last then out.win = true; break end
    shop.RefreshTimes, shop.RefreshCost, gm.ShopRefreshCount = 0, CFG.GameConstants.ShopRefreshCost, 0
    shop:RefreshShop(shopID > 0 and shopID or 100, gm)
    for _ = 1, 30 do
      local a = Policy.shop(gm, shop.ShopItems, shop.RefreshCost, shop.RefreshTimes, last)
      if a.kind == "leave" then break
      elseif a.kind == "use" then assert(ctl:UseConsumable(a.index, {1}), "use refused")
      elseif a.kind == "reroll" then
        shop:RefreshShopManual(gm)
        gm.ShopRefreshCount = shop.RefreshTimes
        say("   reroll")
      else
        local item = shop.ShopItems[a.index]
        if a.sell then say("   sell joker %d", gm.JokerSlots[a.sell].JokerID); gm:SellJoker(a.sell) end
        say("   buy type %d id %s for %d (gain %.2f)", item.Type, tostring(item.Data.JokerID or item.Data.ID), item.Data.Price, a.gain)
        assert(shop:BuyItem(a.index, gm), "purchase refused")
        -- The client rebuilds bought consumables from the tables, as after a server reply.
        for _, list in ipairs({gm.PendingPlanets, gm.ConsumableSlots}) do
          for k, c in ipairs(list) do list[k] = ctl:_RestoreConsumable(c.Type, c.Data.ID) end
        end
        ctl:UsePendingPlanets()
        gm:RecalcHandLimit()
        Policy.sortJokers(gm)
      end
    end
  end
  local ids = {}
  for i, j in ipairs(gm.JokerSlots) do ids[i] = j.JokerID end
  out.jokers, out.money, out.best = table.concat(ids, " "), gm.CurrentMoney, gm.MaxHandScore
  return out
end
