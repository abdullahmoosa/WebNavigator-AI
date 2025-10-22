@echo off
echo Starting UPS Quote Demo...
echo.
python voyager_test.py --controller-provider openai --controller-model gpt-4o-mini --vision-provider openai --vision-model gpt-4o-mini --query "UPS shipping quote" --goal "Complete the UPS quote form and get shipping rates" --task "You must fill ALL fields in order: STEP 1: Fill FROM address with 560 Perry street, auburn, AL 36830 (select autocomplete). STEP 2: Fill TO address with 12380 Morris road, Alpharetta, GA-30005 (select autocomplete). STEP 3: Fill Weight field with 2. STEP 4: Fill Length field with 2. STEP 5: Fill Width field with 2. STEP 6: Fill Height field with 2. STEP 7: Click Get Quotes button. STEP 8: Wait for rates. Look at field status - fill EMPTY fields, skip FILLED fields. Use EXACT selectors shown. DO NOT HALT until rates appear." --steps 50 --slow_mo 300
pause
