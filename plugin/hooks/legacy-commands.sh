#!/usr/bin/env bash
# Every command file a released session-start hook copied into
# ~/.claude/commands/, as "<sha256>  <file name>": one line per version of each
# file that appeared in a release tag. A copy is removed only when its name and
# its exact bytes match a line here, so a file the user wrote or edited stays.
# lux.md is not listed; it is the one bare copy the hook keeps.
#
# Regenerate from the release tags, from the repository root:
#   python3 tests/service/legacy_command_hashes.py
# test_stored_hashes_match_the_release_tags in
# tests/service/test_session_start_commands.py fails when this list drifts.

LUX_LEGACY_COMMAND_HASHES=(
  "abefde8f5a5a5f6e94320eeaf88daa9d4052044735d2b61ee081d09640503e16  callback.pending.md"
  "ad3ce00d3ab30764acdcb2fc93df988245ed5ab5a089ec4232fa80f9396cb85a  display.info.md"
  "1f3f4653284ce5428938ccd176561eece01735a79c59cf02566e73303886f209  display.screenshot.md"
  "786e9b071e09ffe109bed26168cf6728ee9b34e6fb6d50eb1021a1d163002c4a  display.screenshot.md"
  "c49b606b00b7c6b28036a28c06d91956cda6ebdf0d1b2785950141b2cb9028cc  error.ls.md"
  "dcf2a967881fd7f2e77dfe51b1f2d7c8b9b22f2e1f18fd44017c2fba72049a63  event.ls.md"
  "2e506b6a70b3b44b7715a8865c8e1a7c0de23a4dfad48ebe19558a5e64fa86d7  frame.close.md"
  "74f540e0e2d1734bb3c9069ea89d808f06ad8cf5b7c3a580418e74ebedf92118  frame.end.md"
  "615350ec666801b74fee06102bfe27d66c6d1683c4bb219a3aa226e4a22c4f6d  frame.raise.md"
  "f6abcaddc3037de20080ef4933bce663f4cacfeae3e2785a1dbdc5e145dd1421  frame.remove.md"
  "dfa93c9805d61a9329daec6f75abb40e14fdf4e87671d82588920cadf14e8878  menu.ls.md"
  "2d5369689e5d56d2fa294f9afa2fa36db45040abaf7a2ad9af82fcaf26b79d2f  menu.set.md"
  "e805a4d89a1b22d9a0a495644a345ea383ab2a4b7efca8e659867892495b5f21  menu.set.md"
  "221d51f55b4401e1c3d5249e880697bfa53fec85e53b7d386b4080cc0c069cb0  ping.md"
  "6b09de09d4e27ed8e2581009662355f62b44bea4f57af9d2bc6766bd7f1fad22  scene.clear-all.md"
  "e0bacec1cba511c520cb6b659eded694b70d3260490882b1b2a22e454098a06f  scene.clear.md"
  "eda61c4094d26f57dc04c3dc7c009142a493cfc18f9ab4c8f05bf920244b5577  scene.inspect.md"
  "28ae95f950c28956bd46816a750be7e7cc4a6e3a31b7db10a8a3eb99dc7d1102  scene.ls.md"
  "02724778af2748b1ac0078f4a6c5ad6a5b11b99c0d0562274a3f9f88f1d9d4e5  scene.show.md"
  "b538acdd5142e043008d77a033445a5f16173be6d849c75288dbfe4da97ad49a  scene.show.md"
  "106eaec7cdbba724a0c6480bfc58bf2cee3db3d5738250254f7894e6d4aae318  scene.table.md"
  "f662e917f6104f3015c7c14c2ad16734a64fa797c993dda61ef3c7af84ac9d18  scene.table.md"
  "f37da35aece1717df10cabfe5ade36742d8e42114f2f736565c813a9a5104578  scene.update.md"
  "0e9ad99875e41516e2dd5af12e6a0adc3744bfff4c6be1a7546b56f34e43bf83  session.ls.md"
  "f9905d864ec93690e3877c3fd1d0885beb3295b48e2ee751129b61ded5d88b81  topic.publish.md"
  "0b44193a3e4d9876552a26d0139e333151db2ee8bc8ba06314ceb66b3ae6b830  topic.subscribe.md"
  "68fc55cac8ef7730f65289902c2972795875d6fc39c3d9cd5ddd4a573bc93913  topic.unsubscribe.md"
)
